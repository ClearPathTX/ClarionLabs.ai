"""
Visual Patterns API Routes

API endpoints for accessing winning visual patterns and recommendations
to improve Media Generator output.
"""

from datetime import date as _date
from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import OrganizationMetaAdsAccount, User
from app.services.visual_patterns_service import visual_patterns_service
from app.services.prompt_recommendation_service import prompt_recommendation_service
from app.services.copy_learning_service import copy_learning_service

router = APIRouter(prefix="/visual-patterns", tags=["Visual Patterns"])


def _strip_act(account_id: Optional[str]) -> Optional[str]:
    """Strip the Meta 'act_' prefix to match the form used by ad_grades.account_id.

    Mirrors `app.routes.meta_api._strip_act`. `OrganizationMetaAdsAccount.account_id`
    stores the prefixed form; the grading/insights tables store the bare numeric form.
    """
    if account_id and account_id.startswith("act_"):
        return account_id[4:]
    return account_id


def _assert_account_in_org(db: Session, ctx: TenantContext, account_id_bare: str) -> None:
    """Reject requests for a Meta account that does not belong to the user's org.

    Compares the bare numeric `account_id` against the user's
    `OrganizationMetaAdsAccount` rows (stripping the `act_` prefix as needed).
    """
    rows = (
        db.query(OrganizationMetaAdsAccount.account_id)
        .filter(
            OrganizationMetaAdsAccount.organization_id == ctx.org_id,
            OrganizationMetaAdsAccount.is_active == True,
        )
        .all()
    )
    allowed = {_strip_act(r[0]) for r in rows}
    if account_id_bare not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account not accessible to this organization",
        )


class VisualFeatures(BaseModel):
    """Visual features for creative validation."""
    has_faces: bool = Field(False, description="Whether the image contains faces")
    face_count: int = Field(0, description="Number of faces detected")
    has_people: bool = Field(False, description="Whether the image shows people")
    mood: str = Field("", description="Mood/tone of the image")
    image_quality: str = Field("", description="Quality level (low, medium, high, professional)")
    text_amount: str = Field("", description="Amount of text (minimal, moderate, heavy)")
    text_readability: str = Field("", description="Text readability (poor, good, excellent)")
    has_logo: bool = Field(False, description="Whether a logo is present")
    color_temperature: str = Field("", description="Color temperature (warm, neutral, cool)")
    brightness: str = Field("", description="Image brightness (dark, medium, bright)")
    layout_type: str = Field("", description="Composition layout type")
    # Optional extras read from ml_image_features and surfaced in the grade-detail drawer.
    dominant_colors: Optional[List[Any]] = Field(None, description="Top dominant colors from Claude Vision")
    main_subject: Optional[str] = Field(None, description="Main subject of the image")
    scene_type: Optional[str] = Field(None, description="Scene type / setting")
    focal_point: Optional[str] = Field(None, description="Compositional focal point")


class ValidationResult(BaseModel):
    """Result of creative validation."""
    predicted_score: float
    predicted_grade: str
    positives: List[str]
    negatives: List[str]
    suggestions: List[str]
    ready_for_production: bool
    confidence: str


class PromptEnhancementRequest(BaseModel):
    """Request for prompt enhancement."""
    prompt: str = Field(..., description="Base prompt to enhance")
    account_id: Optional[str] = Field(None, description="Account ID for account-specific patterns")


class PromptEnhancementResponse(BaseModel):
    """Response with enhanced prompt."""
    original_prompt: str
    enhanced_prompt: str
    recommendations_used: Dict[str, Any]


@router.get("/winning-patterns")
async def get_winning_patterns(
    account_id: Optional[str] = Query(None, description="Filter by account ID"),
    min_grade: str = Query("B", description="Minimum grade to consider (A, B, C, D, F)")
):
    """
    Get winning visual patterns from top-performing ads.

    Analyzes the visual features of high-performing ads to identify
    patterns that correlate with better CPL and CTR.

    Returns:
        - Pattern distribution (faces, moods, quality levels)
        - Top performing patterns with counts
        - Actionable recommendations for Media Generator
    """
    if min_grade not in ["A", "B", "C", "D", "F"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_grade must be one of: A, B, C, D, F"
        )

    try:
        patterns = visual_patterns_service.get_winning_patterns(
            account_id=account_id,
            min_grade=min_grade
        )
        return patterns
    except Exception as e:
        logger.error(f"Error getting winning patterns: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/recommendations/{account_id}")
async def get_recommendations_for_account(account_id: str):
    """
    Get Media Generator recommendations for a specific account.

    Based on analyzing the account's top-performing ads, returns
    specific recommendations for style presets, mood tones, and
    visual elements to include in new creatives.

    Returns:
        - Recommended style_preset for Media Generator
        - Recommended mood_tone
        - Visual guidelines with importance levels
        - Prompt enhancement phrases
    """
    try:
        patterns = visual_patterns_service.get_winning_patterns(
            account_id=account_id,
            min_grade="B"
        )

        if patterns.get("status") == "error":
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=patterns.get("error", "Unknown error")
            )

        return {
            "account_id": account_id,
            "sample_size": patterns.get("sample_size", 0),
            "performance_benchmarks": patterns.get("performance"),
            "recommendations": patterns.get("recommendations"),
            "pattern_insights": patterns.get("pattern_distribution")
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting recommendations for account {account_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/enhance-prompt", response_model=PromptEnhancementResponse)
async def enhance_prompt(request: PromptEnhancementRequest):
    """
    Enhance a generation prompt with winning visual patterns.

    Takes a base prompt and adds visual recommendations based on
    what works best for the account (or globally if no account specified).

    Example:
        Input: "A serene outdoor scene for addiction treatment"
        Output: "A serene outdoor scene for addiction treatment. Visual style:
                 featuring a friendly, relatable person, warm inviting atmosphere,
                 clean composition with space for text."
    """
    try:
        enhanced_prompt, recommendations = visual_patterns_service.enhance_prompt_with_patterns(
            base_prompt=request.prompt,
            account_id=request.account_id
        )

        return PromptEnhancementResponse(
            original_prompt=request.prompt,
            enhanced_prompt=enhanced_prompt,
            recommendations_used=recommendations
        )
    except Exception as e:
        logger.error(f"Error enhancing prompt: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/validate", response_model=ValidationResult)
async def validate_creative(features: VisualFeatures):
    """
    Validate a creative's visual features against winning patterns.

    Use this before publishing a new creative to predict its performance
    and get suggestions for improvement.

    The validation returns:
        - Predicted score (0-100)
        - Predicted grade (A-F)
        - Positive patterns identified
        - Negative patterns to address
        - Specific suggestions for improvement
        - Whether it's ready for production (A or B grade)
    """
    try:
        result = visual_patterns_service.validate_creative(features.model_dump())
        return ValidationResult(**result)
    except Exception as e:
        logger.error(f"Error validating creative: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/pattern-weights")
async def get_pattern_weights():
    """
    Get the scoring weights for each visual pattern.

    These weights are used in the grading algorithm and show
    how much each visual feature impacts the overall score.
    """
    return {
        "weights": visual_patterns_service.PATTERN_WEIGHTS,
        "description": {
            "positive": "Positive values increase the score",
            "negative": "Negative values decrease the score",
            "scale": "Values represent points added/subtracted from base score of 50"
        },
        "categories": {
            "high_impact": ["has_faces", "mood_hopeful", "quality_professional"],
            "medium_impact": ["has_people", "mood_professional", "text_minimal"],
            "low_impact": ["has_logo", "color_warm", "brightness_bright"]
        }
    }


@router.get("/learned-weights/{account_id}")
async def get_learned_weights(account_id: str):
    """
    Get ML-learned pattern weights for a specific account.

    These are derived from actual ad performance data (A/B vs D/F grade
    comparison) and show which visual patterns correlate with success.
    """
    from app.db.session import get_unscoped_session
    from sqlalchemy import text

    db = get_unscoped_session()
    try:
        rows = db.execute(text("""
            SELECT pattern_type, pattern_name, lift_percentage,
                   confidence_score, insight_text, recommendation,
                   sample_size, top_performer_percentage, bottom_performer_percentage,
                   avg_cpl_with_pattern, avg_cpl_without_pattern
            FROM ml_visual_patterns
            WHERE account_id = :aid
            ORDER BY ABS(lift_percentage) DESC
        """), {"aid": account_id}).fetchall()

        patterns = []
        for r in rows:
            patterns.append({
                "type": r[0], "name": r[1],
                "lift": round(r[2], 1) if r[2] else 0,
                "confidence": round(r[3], 2) if r[3] else 0,
                "insight": r[4], "recommendation": r[5],
                "sample_size": r[6],
                "top_pct": round(r[7], 1) if r[7] else 0,
                "bottom_pct": round(r[8], 1) if r[8] else 0,
                "cpl_with": round(r[9], 2) if r[9] else None,
                "cpl_without": round(r[10], 2) if r[10] else None,
            })

        return {
            "account_id": account_id,
            "patterns": patterns,
            "count": len(patterns),
            "has_sufficient_data": any(p["confidence"] >= 0.5 for p in patterns),
        }
    except Exception as e:
        logger.error(f"Failed to fetch learned weights for {account_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.get("/summary")
async def get_global_summary():
    """
    Get a global summary of visual patterns across all accounts.

    Useful for understanding overall trends and what works
    best across the platform.
    """
    try:
        patterns = visual_patterns_service.get_winning_patterns(
            account_id=None,
            min_grade="B"
        )

        if patterns.get("status") == "error":
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=patterns.get("error", "Unknown error")
            )

        return {
            "status": "success",
            "total_top_performers": patterns.get("sample_size", 0),
            "performance_benchmarks": patterns.get("performance"),
            "key_insights": [
                f"{patterns.get('pattern_distribution', {}).get('faces_present', 0)}% of top ads include faces",
                f"Top mood: {patterns.get('pattern_distribution', {}).get('top_mood', 'N/A')}",
                f"Top quality: {patterns.get('pattern_distribution', {}).get('top_quality', 'N/A')}",
                f"Recommended text amount: {patterns.get('pattern_distribution', {}).get('top_text_amount', 'minimal')}"
            ],
            "top_patterns": patterns.get("top_patterns", [])[:5],
            "recommended_settings": {
                "style_preset": patterns.get("recommendations", {}).get("style_preset", "cinematic"),
                "mood_tone": patterns.get("recommendations", {}).get("mood_tone", "hopeful")
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting global summary: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ============================================================================
# Recommended Prompts Endpoints
# ============================================================================

class TopicPromptRequest(BaseModel):
    """Request for topic-based prompt generation."""
    topic: str = Field(..., description="Topic for the ad (e.g., 'addiction treatment', 'recovery')")
    account_id: Optional[str] = Field(None, description="Account ID for account-specific patterns")


class RecommendedPrompt(BaseModel):
    """A recommended prompt with metadata."""
    id: int
    type: str
    prompt: str
    suggested_headline: str
    suggested_cta: str
    target_emotion: str
    style_preset: str
    mood_tone: str
    visual_elements_applied: Optional[List[str]] = None
    data_driven_insights: Optional[Dict[str, Any]] = None


class RecommendedPromptsResponse(BaseModel):
    """Response with recommended prompts."""
    status: str
    account_id: Optional[str]
    analysis_period_days: int
    generated_at: str
    recommended_prompts: List[Dict[str, Any]]
    insights_used: Dict[str, bool]
    analytics_summary: Dict[str, Any]


@router.get("/recommended-prompts")
async def get_recommended_prompts(
    account_id: Optional[str] = Query(None, description="Account ID for account-specific prompts"),
    days: int = Query(30, description="Days of performance data to analyze"),
    count: int = Query(5, description="Number of prompts to generate", ge=1, le=10)
):
    """
    Get AI-recommended prompts based on Meta ads analytics.

    This endpoint analyzes your top-performing ads, CTAs, demographics,
    and visual patterns to generate optimized prompts for the Media Generator.

    The prompts incorporate:
    - Visual elements that correlate with better performance (faces, moods, etc.)
    - CTA text that drives the most conversions
    - Themes and messaging that resonate with your best audiences
    - Style and mood recommendations from ad grading

    Use these prompts directly in the Media Generator or as inspiration
    for your own creative briefs.
    """
    try:
        result = prompt_recommendation_service.get_recommended_prompts(
            account_id=account_id,
            days=days,
            count=count
        )
        return result
    except Exception as e:
        logger.error(f"Error getting recommended prompts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/recommended-prompts/{account_id}")
async def get_account_recommended_prompts(
    account_id: str,
    days: int = Query(30, description="Days of performance data to analyze"),
    count: int = Query(5, description="Number of prompts to generate", ge=1, le=10)
):
    """
    Get AI-recommended prompts for a specific account.

    Analyzes the account's historical performance to generate
    prompts tailored to what works best for that account.
    """
    try:
        result = prompt_recommendation_service.get_recommended_prompts(
            account_id=account_id,
            days=days,
            count=count
        )
        return result
    except Exception as e:
        logger.error(f"Error getting recommended prompts for account {account_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/generate-prompt")
async def generate_prompt_for_topic(request: TopicPromptRequest):
    """
    Generate an optimized prompt for a specific topic.

    Takes a topic (e.g., "addiction treatment", "family recovery")
    and generates a detailed prompt optimized with learned visual patterns.

    This is useful when you have a specific campaign idea and want
    AI assistance to craft the optimal visual description.
    """
    try:
        result = prompt_recommendation_service.get_prompt_for_topic(
            topic=request.topic,
            account_id=request.account_id
        )
        return result
    except Exception as e:
        logger.error(f"Error generating prompt for topic: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/quick-prompts")
async def get_quick_prompts(
    account_id: Optional[str] = Query(None, description="Account ID for account-specific patterns")
):
    """
    Get a quick list of ready-to-use prompts with recommended settings.

    These are pre-built prompts covering common scenarios, each optimized
    with the current best-performing visual patterns.

    Perfect for quickly generating test creatives or getting inspiration.
    """
    try:
        result = prompt_recommendation_service.get_recommended_prompts(
            account_id=account_id,
            days=30,
            count=7
        )

        # Simplify response for quick usage
        quick_prompts = []
        for p in result.get("recommended_prompts", []):
            quick_prompts.append({
                "prompt": p.get("prompt"),
                "headline": p.get("suggested_headline"),
                "cta": p.get("suggested_cta"),
                "style": p.get("style_preset"),
                "mood": p.get("mood_tone"),
                "use_case": p.get("type", "").replace("_", " ").title()
            })

        return {
            "prompts": quick_prompts,
            "usage_tip": "Copy any prompt directly to Media Generator chat and say 'make me an ad using this prompt'",
            "patterns_applied": result.get("insights_used", {})
        }
    except Exception as e:
        logger.error(f"Error getting quick prompts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ============================================================================
# Copy Learning Endpoints - ML-powered headline/body optimization
# ============================================================================

class CopyGenerationRequest(BaseModel):
    """Request for generating optimized ad copy."""
    image_prompt: str = Field(..., description="The image/visual prompt to match copy with")
    account_id: Optional[str] = Field(None, description="Account ID for account-specific patterns")
    style: str = Field("professional", description="Copy style: professional, emotional, urgent, conversational")


class CopyGradeRequest(BaseModel):
    """Request for grading ad copy."""
    headline: str = Field(..., description="The headline to grade")
    body: str = Field(..., description="The body/primary text to grade")
    cta_type: Optional[str] = Field(None, description="CTA type (e.g., CALL_NOW, LEARN_MORE)")
    account_id: Optional[str] = Field(None, description="Account ID for account-specific grading")


class CopyVariationsRequest(BaseModel):
    """Request for generating copy variations."""
    headline: str = Field(..., description="Base headline to create variations of")
    body: str = Field(..., description="Base body text to create variations of")
    account_id: Optional[str] = Field(None, description="Account ID for account-specific patterns")
    count: int = Field(3, ge=1, le=5, description="Number of variations to generate")


@router.get("/copy-patterns")
async def get_copy_patterns(
    account_id: Optional[str] = Query(None, description="Account ID for account-specific analysis"),
    days: int = Query(30, description="Days of performance data to analyze")
):
    """
    Analyze headline and body text patterns from top-performing ads.

    This endpoint uses ML to identify:
    - What makes headlines convert (length, keywords, structure)
    - Body text patterns that drive lower CPL
    - Emotional triggers that resonate with your audience
    - Optimal copy characteristics based on real performance data

    Use these insights to craft better ad copy for the Media Generator.
    """
    try:
        result = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=days
        )
        return result
    except Exception as e:
        logger.error(f"Error analyzing copy patterns: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/copy-patterns/{account_id}")
async def get_account_copy_patterns(
    account_id: str,
    days: int = Query(30, description="Days of performance data to analyze")
):
    """
    Get copy patterns for a specific account.

    Returns account-specific insights on what headline and body
    text patterns perform best for this account's audience.
    """
    try:
        result = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=days
        )
        return result
    except Exception as e:
        logger.error(f"Error analyzing copy patterns for account {account_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/generate-copy")
async def generate_copy_for_image(request: CopyGenerationRequest):
    """
    Generate optimized headline and body text for a specific image.

    Uses ML-learned patterns from your top-performing ads to create
    copy that matches the visual and drives conversions.

    The generated copy incorporates:
    - Optimal headline length for your audience
    - Keywords that correlate with lower CPL
    - Emotional triggers from your best performers
    - Structure patterns that drive action

    Example:
        Input image_prompt: "A hopeful person looking at sunrise over mountains"
        Output:
            headline: "Your New Beginning Starts Today"
            body: "Take the first step toward recovery. Our compassionate team is ready to help you build a brighter future."
    """
    try:
        result = await copy_learning_service.generate_copy_for_image(
            image_prompt=request.image_prompt,
            account_id=request.account_id,
            style=request.style
        )
        return result
    except Exception as e:
        logger.error(f"Error generating copy: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/copy-variations")
async def get_copy_variations(request: CopyVariationsRequest):
    """
    Generate A/B test variations of existing ad copy.

    Takes your current headline and body text and creates
    variations optimized for different patterns:
    - Urgency-focused variations
    - Question-based variations
    - Action-oriented variations
    - Emotion-focused variations
    - Shortened/punchy variations

    Use these for A/B testing to find what works best.
    """
    try:
        variations = copy_learning_service.get_copy_variations(
            base_headline=request.headline,
            base_body=request.body,
            account_id=request.account_id,
            count=request.count
        )
        return {
            "status": "success",
            "original": {
                "headline": request.headline,
                "body": request.body
            },
            "variations": variations,
            "usage_tip": "Test these variations to find what resonates with your audience"
        }
    except Exception as e:
        logger.error(f"Error generating copy variations: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/copy-recommendations")
async def get_copy_recommendations(
    account_id: Optional[str] = Query(None, description="Account ID for account-specific recommendations")
):
    """
    Get actionable copy recommendations based on performance analysis.

    Returns specific, data-driven recommendations for:
    - Headline writing (length, keywords, structure)
    - Body text optimization
    - CTAs that convert
    - Emotional triggers to use

    These recommendations are based on ML analysis of your
    actual ad performance data.
    """
    try:
        patterns = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=30
        )

        if patterns.get("status") != "success":
            return {
                "status": "limited_data",
                "message": "Not enough performance data for personalized recommendations",
                "default_recommendations": {
                    "headline": [
                        "Keep headlines to 3-7 words for mobile",
                        "Start with action verbs (Call, Get, Start)",
                        "Include emotional hooks (Hope, Help, Family)"
                    ],
                    "body": [
                        "Lead with the benefit, not the feature",
                        "Keep under 125 characters for full visibility",
                        "End with a clear call to action"
                    ]
                }
            }

        return {
            "status": "success",
            "account_id": account_id,
            "recommendations": patterns.get("recommendations", {}),
            "optimal_characteristics": patterns.get("optimal_characteristics", {}),
            "top_performing_examples": patterns.get("top_performing_copy", [])[:5]
        }
    except Exception as e:
        logger.error(f"Error getting copy recommendations: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/grade-copy")
async def grade_ad_copy(request: CopyGradeRequest):
    """
    Grade headline and body text based on ML-learned patterns.

    This endpoint analyzes your ad copy against patterns learned from
    top-performing ads and returns:
    - Overall copy score (0-100)
    - Headline grade with detailed analysis
    - Body text grade with structure insights
    - Specific improvement recommendations

    The grading considers:
    - Length optimization (compared to your best performers)
    - Keyword usage (top-converting words)
    - Opening patterns (empathy hooks, benefit leads, etc.)
    - CTA presence and strength
    - Pattern matching with winning formulas

    Use this before publishing to ensure your copy is optimized.
    """
    try:
        result = copy_learning_service.grade_ad_copy(
            headline=request.headline,
            body=request.body,
            cta_type=request.cta_type,
            account_id=request.account_id
        )
        return result
    except Exception as e:
        logger.error(f"Error grading copy: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/copy-grade-summary")
async def get_copy_grade_summary(
    account_id: Optional[str] = Query(None, description="Account ID")
):
    """
    Get a summary of what makes copy perform well for this account.

    Returns the key factors used in copy grading:
    - Optimal headline characteristics
    - Optimal body text characteristics
    - Top performing patterns
    - Winning formulas

    Use this to understand how the grading system works and what
    to optimize for in your copy.
    """
    try:
        patterns = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=30
        )

        if patterns.get("status") != "success":
            return {
                "status": "limited_data",
                "message": "Not enough data for account-specific grading criteria",
                "default_criteria": {
                    "headline": {
                        "optimal_length": "40-60 characters",
                        "key_patterns": ["action", "hope", "urgency"],
                        "winning_structures": ["action_start", "question", "direct_address"]
                    },
                    "body": {
                        "optimal_length": "80-150 characters",
                        "optimal_sentences": "2-3 sentences",
                        "winning_openings": ["empathy_hook", "benefit_hook"],
                        "should_have_cta": True,
                        "winning_formula": "Empathy Hook → Support → CTA"
                    }
                }
            }

        body_analysis = patterns.get("body_patterns", {}).get("body_analysis", {})

        return {
            "status": "success",
            "account_id": account_id,
            "grading_criteria": {
                "headline": {
                    "optimal_length": patterns.get("optimal_characteristics", {}).get("headline", {}).get("recommended_length", {}),
                    "top_keywords": patterns.get("headline_patterns", {}).get("top_keywords", [])[:10],
                    "dominant_patterns": patterns.get("headline_patterns", {}).get("dominant_patterns", []),
                    "winning_structures": patterns.get("headline_patterns", {}).get("structures", [])
                },
                "body": {
                    "optimal_length": patterns.get("optimal_characteristics", {}).get("body", {}).get("recommended_length", {}),
                    "optimal_sentences": body_analysis.get("avg_sentences", 2),
                    "top_opening_pattern": body_analysis.get("top_opening", "empathy_hook"),
                    "pct_with_cta_ending": body_analysis.get("pct_with_cta_ending", 0),
                    "pct_with_social_proof": body_analysis.get("pct_with_social_proof", 0),
                    "winning_formula": body_analysis.get("winning_formula", "Mixed approach"),
                    "top_keywords": patterns.get("body_patterns", {}).get("top_keywords", [])[:10]
                }
            },
            "sample_size": patterns.get("sample_size", 0),
            "top_examples": patterns.get("top_performing_copy", [])[:3]
        }
    except Exception as e:
        logger.error(f"Error getting copy grade summary: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ============================================================================
# Copy Feedback Loop Endpoints - ML automation monitoring and control
# ============================================================================

@router.get("/copy-feedback-status")
async def get_copy_feedback_loop_status():
    """
    Get the current status of the copy ML feedback loop.

    Returns:
    - Copy tracking status (pending, collected, analyzed counts)
    - Recently updated pattern weights
    - Overall feedback loop health

    Use this to monitor the automated ML pipeline.
    """
    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.get_feedback_loop_status()
        return result
    except Exception as e:
        logger.error(f"Error getting copy feedback status: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/copy-feedback/collect")
async def trigger_copy_performance_collection(days: int = Query(7, description="Days of data to collect")):
    """
    Manually trigger copy performance collection.

    This collects performance data (impressions, clicks, leads, CPL)
    for copy that has been deployed to Meta ads.

    Normally runs automatically daily at 7:30 AM UTC.
    """
    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.collect_deployed_copy_performance(days=days)
        return result
    except Exception as e:
        logger.error(f"Error collecting copy performance: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/copy-feedback/train")
async def trigger_copy_weight_training(
    account_id: Optional[str] = Query(None, description="Account ID to train, or null for global")
):
    """
    Manually trigger copy pattern weight training.

    This retrains the ML weights based on collected performance data,
    adjusting pattern weights to favor what's actually working.

    Normally runs automatically weekly on Sunday at 6 AM UTC.
    """
    try:
        from app.services.copy_feedback_loop_service import copy_feedback_loop_service

        result = copy_feedback_loop_service.update_pattern_weights(account_id=account_id)
        return result
    except Exception as e:
        logger.error(f"Error training copy weights: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/copy-pattern-weights")
async def get_copy_pattern_weights(
    account_id: Optional[str] = Query(None, description="Account ID, or null for global weights")
):
    """
    Get the current ML-learned pattern weights for copy scoring.

    Returns the weights used in copy grading, which are adjusted
    based on real performance data through the feedback loop.

    Weights > 1.0 indicate patterns that perform above average.
    Weights < 1.0 indicate patterns that underperform.
    """
    try:
        from app.db.session import SessionLocal
        from sqlalchemy import text

        db = SessionLocal()
        try:
            query = """
                SELECT
                    pattern_type,
                    urgency_weight,
                    hope_weight,
                    trust_weight,
                    emotion_weight,
                    action_weight,
                    question_weight,
                    keyword_weights,
                    optimal_length_center,
                    model_version,
                    training_samples,
                    last_trained
                FROM copy_pattern_weights
                WHERE account_id IS NOT DISTINCT FROM :account_id
            """
            results = db.execute(text(query), {"account_id": account_id}).fetchall()

            if not results:
                return {
                    "status": "no_weights",
                    "message": "No trained weights found. Run training first.",
                    "account_id": account_id
                }

            weights = {}
            for row in results:
                weights[row[0]] = {
                    "urgency_weight": float(row[1]) if row[1] else 1.0,
                    "hope_weight": float(row[2]) if row[2] else 1.0,
                    "trust_weight": float(row[3]) if row[3] else 1.0,
                    "emotion_weight": float(row[4]) if row[4] else 1.0,
                    "action_weight": float(row[5]) if row[5] else 1.0,
                    "question_weight": float(row[6]) if row[6] else 1.0,
                    "keyword_weights": row[7],
                    "optimal_length": row[8],
                    "model_version": row[9],
                    "training_samples": row[10],
                    "last_trained": row[11].isoformat() if row[11] else None
                }

            return {
                "status": "success",
                "account_id": account_id or "global",
                "weights": weights
            }
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Error getting copy pattern weights: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ============================================================================
# Ad Creative Grading — dashboard surface endpoints
# ============================================================================
#
# Two endpoints power the Meta dashboard's Creative Library grade view:
#
#   GET /visual-patterns/account-grades         — list latest grade per ad
#   GET /visual-patterns/ad-grade-detail/{id}   — composite drawer payload
#
# These are descriptive-only (no implement/reject lifecycle). The grading
# data comes from the daily `daily_visual_analysis_and_grading` Celery task
# (app/workers/visual_grading_tasks.py).

_VALID_GRADES = {"A", "B", "C", "D", "F"}


class AdGradeRow(BaseModel):
    """One row in the grades list for the Creative Library grid."""
    ad_id: str
    account_id: str
    overall_grade: str
    overall_score: Optional[float] = None
    visual_score: Optional[float] = None
    performance_score: Optional[float] = None
    current_ctr: Optional[float] = None
    current_cpl: Optional[float] = None
    current_spend: Optional[float] = None
    current_leads: Optional[int] = None
    current_impressions: Optional[int] = None
    ctr_vs_avg: Optional[float] = None
    cpl_vs_avg: Optional[float] = None
    grade_date: Optional[_date] = None


class AccountPatternRow(BaseModel):
    """One ml_visual_patterns row, shaped for the drawer."""
    pattern_type: str
    pattern_name: str
    lift_percentage: Optional[float] = None
    confidence_score: Optional[float] = None
    insight_text: Optional[str] = None
    recommendation: Optional[str] = None
    sample_size: Optional[int] = None
    top_performer_percentage: Optional[float] = None
    bottom_performer_percentage: Optional[float] = None
    avg_cpl_with_pattern: Optional[float] = None
    avg_cpl_without_pattern: Optional[float] = None


class AccountPatterns(BaseModel):
    """Top + bottom patterns for the account, with a sufficient-data flag."""
    top: List[AccountPatternRow]
    bottom: List[AccountPatternRow]
    # `sample >= 10` crosses the producer's sigmoid (confidence >= 0.5).
    # See app/workers/visual_grading_tasks.py:645.
    has_sufficient_data: bool
    sample_size: int


class AdGradeDetail(BaseModel):
    """Composite payload for the Grade Details drawer."""
    grade: AdGradeRow
    positive_patterns: List[str] = []
    negative_patterns: List[str] = []
    strengths: List[str] = []
    weaknesses: List[str] = []
    recommendations: List[str] = []
    visual_features: Optional[VisualFeatures] = None
    account_patterns: AccountPatterns


def _coerce_str_list(raw: Any) -> List[str]:
    """JSONB columns on ad_grades can be list[str], list[dict], or None."""
    if not raw:
        return []
    if isinstance(raw, str):
        # Under SQLite the JSONB shim returns a JSON-encoded string; decode.
        import json as _json
        try:
            raw = _json.loads(raw)
        except Exception:
            return []
    if isinstance(raw, list):
        out: List[str] = []
        for item in raw:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                # Producer sometimes writes {pattern: ..., reason: ...} shape;
                # fall back to first string value.
                for v in item.values():
                    if isinstance(v, str):
                        out.append(v)
                        break
        return out
    return []


def _coerce_json_value(raw: Any) -> Any:
    """JSONB scalar/list values may come back as a JSON-encoded string under SQLite."""
    if isinstance(raw, str):
        import json as _json
        try:
            return _json.loads(raw)
        except Exception:
            return None
    return raw


@router.get("/account-grades", response_model=List[AdGradeRow])
async def list_account_grades(
    account_id: str = Query(..., description="Meta ad account id (with or without 'act_' prefix)"),
    min_grade: Optional[str] = Query(None, description="Upper bound: 'C' returns A/B/C only"),
    days: int = Query(30, ge=1, le=365, description="Reserved for future stale-grade gating"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List the latest grade for every ad in this account.

    Returns one row per ad_id, sourced from the most-recent grade_date in
    ad_grades. The frontend joins these rows to MetaAd.thumbnail_url
    client-side by ad_id; ads without a grade simply render without a pill.
    """
    bare = _strip_act(account_id)
    if not bare:
        raise HTTPException(status_code=400, detail="account_id is required")
    if min_grade is not None and min_grade not in _VALID_GRADES:
        raise HTTPException(
            status_code=400, detail="min_grade must be one of A, B, C, D, F"
        )

    _assert_account_in_org(db, ctx, bare)

    query = text(
        """
        SELECT
            g.ad_id, g.account_id, g.overall_grade, g.overall_score,
            g.visual_score, g.performance_score,
            g.current_ctr, g.current_cpl, g.current_spend,
            g.current_leads, g.current_impressions,
            g.ctr_vs_avg, g.cpl_vs_avg, g.grade_date
        FROM ad_grades g
        WHERE g.account_id = :account_id
          AND g.grade_date = (
              SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :account_id
          )
          AND (:min_grade IS NULL OR g.overall_grade <= :min_grade)
        ORDER BY g.overall_score DESC NULLS LAST
        """
    )

    try:
        rows = db.execute(
            query, {"account_id": bare, "min_grade": min_grade}
        ).fetchall()
    except Exception as e:
        logger.error(f"list_account_grades failed for {bare}: {e}")
        raise HTTPException(status_code=500, detail="Failed to load account grades")

    return [AdGradeRow(**dict(r._mapping)) for r in rows]


@router.get("/ad-grade-detail/{ad_id}", response_model=AdGradeDetail)
async def get_ad_grade_detail(
    ad_id: str,
    account_id: str = Query(..., description="Meta ad account id (with or without 'act_' prefix)"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Composite payload for the Grade Details drawer.

    Returns the ad's grade row + JSONB pattern/strength/weakness/recommendation
    arrays + visual_features (left-joined, may be None) + the account's top 5
    and bottom 5 ml_visual_patterns with a `has_sufficient_data` gate.
    """
    bare = _strip_act(account_id)
    if not bare:
        raise HTTPException(status_code=400, detail="account_id is required")
    _assert_account_in_org(db, ctx, bare)

    grade_row = db.execute(
        text(
            """
            SELECT
                g.ad_id, g.account_id, g.overall_grade, g.overall_score,
                g.visual_score, g.performance_score,
                g.current_ctr, g.current_cpl, g.current_spend,
                g.current_leads, g.current_impressions,
                g.ctr_vs_avg, g.cpl_vs_avg, g.grade_date,
                g.image_hash,
                g.positive_patterns, g.negative_patterns,
                g.strengths, g.weaknesses, g.recommendations
            FROM ad_grades g
            WHERE g.account_id = :account_id AND g.ad_id = :ad_id
              AND g.grade_date = (
                  SELECT MAX(grade_date) FROM ad_grades
                  WHERE account_id = :account_id AND ad_id = :ad_id
              )
            LIMIT 1
            """
        ),
        {"account_id": bare, "ad_id": ad_id},
    ).first()

    if not grade_row:
        raise HTTPException(status_code=404, detail="No grade found for this ad")

    image_hash = grade_row.image_hash
    features: Optional[VisualFeatures] = None
    if image_hash:
        f = db.execute(
            text(
                """
                SELECT
                    has_faces, face_count, has_people,
                    mood, image_quality,
                    text_amount, text_readability, has_logo,
                    color_temperature, brightness, layout_type,
                    dominant_colors, main_subject, scene_type, focal_point
                FROM ml_image_features
                WHERE account_id = :account_id AND image_hash = :image_hash
                LIMIT 1
                """
            ),
            {"account_id": bare, "image_hash": image_hash},
        ).first()
        if f:
            features = VisualFeatures(
                has_faces=bool(f.has_faces) if f.has_faces is not None else False,
                face_count=int(f.face_count) if f.face_count is not None else 0,
                has_people=bool(f.has_people) if f.has_people is not None else False,
                mood=f.mood or "",
                image_quality=f.image_quality or "",
                text_amount=f.text_amount or "",
                text_readability=f.text_readability or "",
                has_logo=bool(f.has_logo) if f.has_logo is not None else False,
                color_temperature=f.color_temperature or "",
                brightness=f.brightness or "",
                layout_type=f.layout_type or "",
                dominant_colors=_coerce_json_value(f.dominant_colors),
                main_subject=f.main_subject,
                scene_type=f.scene_type,
                focal_point=f.focal_point,
            )

    pattern_rows = db.execute(
        text(
            """
            SELECT pattern_type, pattern_name, lift_percentage, confidence_score,
                   insight_text, recommendation, sample_size,
                   top_performer_percentage, bottom_performer_percentage,
                   avg_cpl_with_pattern, avg_cpl_without_pattern
            FROM ml_visual_patterns
            WHERE account_id = :account_id
            ORDER BY lift_percentage DESC NULLS LAST
            """
        ),
        {"account_id": bare},
    ).fetchall()

    patterns_all = [AccountPatternRow(**dict(r._mapping)) for r in pattern_rows]
    top_patterns = patterns_all[:5]
    bottom_patterns = sorted(
        patterns_all, key=lambda p: (p.lift_percentage if p.lift_percentage is not None else 0)
    )[:5]
    biggest_sample = max((p.sample_size or 0 for p in patterns_all), default=0)

    grade_payload = AdGradeRow(
        ad_id=grade_row.ad_id,
        account_id=grade_row.account_id,
        overall_grade=grade_row.overall_grade,
        overall_score=grade_row.overall_score,
        visual_score=grade_row.visual_score,
        performance_score=grade_row.performance_score,
        current_ctr=grade_row.current_ctr,
        current_cpl=grade_row.current_cpl,
        current_spend=grade_row.current_spend,
        current_leads=grade_row.current_leads,
        current_impressions=grade_row.current_impressions,
        ctr_vs_avg=grade_row.ctr_vs_avg,
        cpl_vs_avg=grade_row.cpl_vs_avg,
        grade_date=grade_row.grade_date,
    )

    return AdGradeDetail(
        grade=grade_payload,
        positive_patterns=_coerce_str_list(grade_row.positive_patterns),
        negative_patterns=_coerce_str_list(grade_row.negative_patterns),
        strengths=_coerce_str_list(grade_row.strengths),
        weaknesses=_coerce_str_list(grade_row.weaknesses),
        recommendations=_coerce_str_list(grade_row.recommendations),
        visual_features=features,
        account_patterns=AccountPatterns(
            top=top_patterns,
            bottom=bottom_patterns,
            has_sufficient_data=biggest_sample >= 10,
            sample_size=biggest_sample,
        ),
    )
