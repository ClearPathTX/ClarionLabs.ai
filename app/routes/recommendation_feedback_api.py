"""
Recommendation Feedback API

Endpoints for managing AI recommendation feedback and tracking outcomes.
"""
from datetime import datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import and_, func, text
from sqlalchemy.orm import Session

from app.core.security import get_current_user, get_current_organization, OrganizationContext
from app.models.sqlalchemy_models import User
from app.models.recommendation_feedback import RecommendationFeedback
from app.db.session import get_marketing_db, set_rls_context
from app.utils.ad_group_categorizer import categorize_recommendation_cost

router = APIRouter(prefix="/recommendations", tags=["Recommendation Feedback"])


# Pydantic Models
class MarkImplementedRequest(BaseModel):
    """Mark a recommendation as implemented"""
    recommendation_id: int
    implementation_notes: Optional[str] = None


class RejectRecommendationRequest(BaseModel):
    """Reject a recommendation"""
    recommendation_id: int
    rejection_reason: Optional[str] = None


class RateRecommendationRequest(BaseModel):
    """Rate a recommendation after outcome is measured"""
    recommendation_id: int
    rating: int  # 1-5 stars
    user_feedback: Optional[str] = None


class SaveDecisionRequest(BaseModel):
    """Save user's decision on a recommendation"""
    recommendation_id: int
    user_decision: str  # What the user actually decided to do
    decision_outcome: Optional[str] = None  # 'better', 'same', 'worse'


class RecommendationResponse(BaseModel):
    """Response with recommendation details"""
    id: int
    campaign_id: int
    campaign_name: Optional[str]
    source_question: Optional[str]
    recommendation_type: str
    recommendation_text: str
    recommendation_data: Optional[dict]
    feedback_status: str
    cost_category: Optional[str]
    implementation_date: Optional[datetime]
    measurement_date: Optional[datetime]
    calls_before: Optional[int]
    calls_after: Optional[int]
    impact_score: Optional[float]
    success: Optional[bool]
    confidence_score: Optional[float]
    user_rating: Optional[int]
    user_decision: Optional[str]
    decision_date: Optional[datetime]
    decision_outcome: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class OutcomesSummary(BaseModel):
    """Summary of recommendation outcomes"""
    total_recommendations: int
    total_implemented: int
    total_measured: int
    total_successful: int
    success_rate: float
    average_calls_improvement: float
    average_impact_score: float


class CreateRecommendationRequest(BaseModel):
    """Create a new recommendation"""
    campaign_id: int
    campaign_name: Optional[str] = None
    recommendation_type: str  # e.g., 'pause_keyword', 'scale_budget', 'optimize_bidding'
    recommendation_text: str
    recommendation_data: Optional[dict] = None
    confidence_score: Optional[float] = None
    source_question: Optional[str] = None
    conversation_id: Optional[int] = None
    message_id: Optional[int] = None


@router.post("/feedback", response_model=RecommendationResponse)
async def create_recommendation(
    request: CreateRecommendationRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """
    Create a new recommendation for tracking

    This endpoint allows saving AI-generated recommendations to the database
    so users can track implementation and measure outcomes.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        # Categorize ad group cost if available
        cost_category = categorize_recommendation_cost(
            recommendation_data=request.recommendation_data,
            ad_group_name=request.campaign_name
        )

        recommendation = RecommendationFeedback(
            user_id=current_user.id,
            campaign_id=request.campaign_id,
            campaign_name=request.campaign_name,
            source_question=request.source_question,
            conversation_id=request.conversation_id,
            message_id=request.message_id,
            recommendation_type=request.recommendation_type,
            recommendation_text=request.recommendation_text,
            recommendation_data=request.recommendation_data,
            confidence_score=request.confidence_score,
            cost_category=cost_category,
            feedback_status='pending',
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )

        db.add(recommendation)
        db.commit()
        db.refresh(recommendation)

        logger.info(f"Created recommendation {recommendation.id} for user {current_user.id}, campaign {request.campaign_id}, cost_category={cost_category}")

        return RecommendationResponse.model_validate(recommendation)

    except Exception as e:
        logger.error(f"Error creating recommendation: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/feedback/implemented")
async def mark_as_implemented(
    request: MarkImplementedRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """
    Mark a recommendation as implemented

    Captures current metrics as "before" baseline and sets status to 'measuring'.
    The background job will measure outcomes 7 days later.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        # Get the recommendation
        recommendation = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == request.recommendation_id,
            RecommendationFeedback.user_id == current_user.id
        ).first()

        if not recommendation:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        if recommendation.feedback_status != 'pending':
            raise HTTPException(
                status_code=400,
                detail=f"Recommendation already {recommendation.feedback_status}"
            )

        # Capture current metrics as "before" baseline
        # Query campaign_performance for the last 7 days
        from app.db.session import get_marketing_db, set_rls_context
        marketing_db = next(get_marketing_db())

        seven_days_ago = datetime.now() - timedelta(days=7)

        query = text("""
            SELECT
                COUNT(DISTINCT cld.call_id) as calls,
                COALESCE(SUM(cp.conversions), 0) as conversions,
                COALESCE(SUM(cp.cost_micros / 1000000.0), 0) as cost,
                COALESCE(AVG(cp.click_through_rate), 0) as ctr,
                COALESCE(AVG(cp.average_cpc), 0) as cpc
            FROM campaign_performance cp
            LEFT JOIN call_level_data cld ON cld.campaign_id = cp.campaign_id
                AND cld.call_datetime >= :start_date
            WHERE cp.campaign_id = :campaign_id
                AND cp.date >= :start_date
        """)

        result = marketing_db.execute(
            query,
            {
                'campaign_id': recommendation.campaign_id,
                'start_date': seven_days_ago
            }
        ).fetchone()

        if result:
            recommendation.calls_before = result[0] if result[0] else 0
            recommendation.conversions_before = float(result[1]) if result[1] else 0.0
            recommendation.cost_before = float(result[2]) if result[2] else 0.0
            recommendation.ctr_before = float(result[3]) if result[3] else 0.0
            recommendation.cpc_before = float(result[4]) if result[4] else 0.0

        # Update status
        recommendation.feedback_status = 'measuring'
        recommendation.implementation_date = datetime.utcnow()
        recommendation.implementation_notes = request.implementation_notes
        recommendation.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(recommendation)

        logger.info(
            f"Recommendation {recommendation.id} marked as implemented by user {current_user.id}. "
            f"Baseline: {recommendation.calls_before} calls"
        )

        return {
            "status": "success",
            "message": "Recommendation marked as implemented. We'll measure the outcome in 7 days.",
            "recommendation": RecommendationResponse.from_orm(recommendation)
        }

    except Exception as e:
        logger.error(f"Error marking recommendation as implemented: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/feedback/rejected")
async def reject_recommendation(
    request: RejectRecommendationRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """Mark a recommendation as rejected"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        recommendation = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == request.recommendation_id,
            RecommendationFeedback.user_id == current_user.id
        ).first()

        if not recommendation:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        recommendation.feedback_status = 'rejected'
        recommendation.user_feedback = request.rejection_reason
        recommendation.updated_at = datetime.utcnow()

        db.commit()

        logger.info(f"Recommendation {recommendation.id} rejected by user {current_user.id}")

        return {
            "status": "success",
            "message": "Recommendation rejected"
        }

    except Exception as e:
        logger.error(f"Error rejecting recommendation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/feedback/{recommendation_id}/rating")
async def rate_recommendation(
    recommendation_id: int,
    request: RateRecommendationRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """Add user rating to a recommendation"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        if not (1 <= request.rating <= 5):
            raise HTTPException(status_code=400, detail="Rating must be between 1 and 5")

        recommendation = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == recommendation_id,
            RecommendationFeedback.user_id == current_user.id
        ).first()

        if not recommendation:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        recommendation.user_rating = request.rating
        if request.user_feedback:
            recommendation.user_feedback = request.user_feedback
        recommendation.updated_at = datetime.utcnow()

        db.commit()

        return {
            "status": "success",
            "message": "Rating saved"
        }

    except Exception as e:
        logger.error(f"Error rating recommendation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/feedback/{recommendation_id}/decision")
async def save_decision(
    recommendation_id: int,
    request: SaveDecisionRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """
    Save user's decision on a recommendation

    This allows users to record what they actually decided to do,
    which may differ from the AI recommendation. This data is used
    for ML learning to improve future recommendations.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        recommendation = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == recommendation_id,
            RecommendationFeedback.user_id == current_user.id
        ).first()

        if not recommendation:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        recommendation.user_decision = request.user_decision
        recommendation.decision_date = datetime.utcnow()
        if request.decision_outcome:
            recommendation.decision_outcome = request.decision_outcome
        recommendation.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(recommendation)

        logger.info(f"Saved decision for recommendation {recommendation_id} by user {current_user.id}")

        return {
            "status": "success",
            "message": "Decision saved successfully",
            "recommendation": RecommendationResponse.model_validate(recommendation)
        }

    except Exception as e:
        logger.error(f"Error saving decision: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/feedback", response_model=List[RecommendationResponse])
async def list_recommendations(
    campaign_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """
    List recommendations with optional filters

    Filters:
    - campaign_id: Filter by campaign
    - status: Filter by feedback_status (pending, implemented, rejected, measuring)
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        logger.info(f"Listing recommendations for user {current_user.id} with filters: campaign_id={campaign_id}, status={status}, limit={limit}, offset={offset}")

        query = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.user_id == current_user.id
        )

        if campaign_id:
            query = query.filter(RecommendationFeedback.campaign_id == campaign_id)

        if status:
            query = query.filter(RecommendationFeedback.feedback_status == status)

        # Order by created_at descending (newest first)
        query = query.order_by(RecommendationFeedback.created_at.desc())

        recommendations = query.offset(offset).limit(limit).all()

        logger.info(f"Found {len(recommendations)} recommendations for user {current_user.id}")
        if len(recommendations) > 0:
            logger.info(f"First recommendation: ID={recommendations[0].id}, type={recommendations[0].recommendation_type}, status={recommendations[0].feedback_status}")

        return [RecommendationResponse.from_orm(rec) for rec in recommendations]

    except Exception as e:
        logger.error(f"Error listing recommendations: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/feedback/{recommendation_id}", response_model=RecommendationResponse)
async def get_recommendation(
    recommendation_id: int,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific recommendation by ID"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        recommendation = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == recommendation_id,
            RecommendationFeedback.user_id == current_user.id
        ).first()

        if not recommendation:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        return RecommendationResponse.from_orm(recommendation)

    except Exception as e:
        logger.error(f"Error getting recommendation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/outcomes/summary", response_model=OutcomesSummary)
async def get_outcomes_summary(
    campaign_id: Optional[int] = Query(None),
    days: int = Query(30, description="Look back this many days"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get summary of recommendation outcomes

    Returns:
    - Total recommendations
    - Success rate
    - Average improvement metrics
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        start_date = datetime.now() - timedelta(days=days)

        query = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.user_id == current_user.id,
            RecommendationFeedback.created_at >= start_date
        )

        if campaign_id:
            query = query.filter(RecommendationFeedback.campaign_id == campaign_id)

        total_recommendations = query.count()

        total_implemented = query.filter(
            RecommendationFeedback.feedback_status.in_(['implemented', 'measuring'])
        ).count()

        measured_query = query.filter(
            RecommendationFeedback.measurement_date.isnot(None)
        )
        total_measured = measured_query.count()

        successful_query = measured_query.filter(
            RecommendationFeedback.success == True
        )
        total_successful = successful_query.count()

        success_rate = (total_successful / total_measured * 100) if total_measured > 0 else 0.0

        # Calculate average improvements
        measured_recs = measured_query.filter(
            RecommendationFeedback.calls_before.isnot(None),
            RecommendationFeedback.calls_after.isnot(None)
        ).all()

        if measured_recs:
            calls_improvements = [
                ((rec.calls_after - rec.calls_before) / rec.calls_before * 100) if rec.calls_before > 0 else 0
                for rec in measured_recs
            ]
            avg_calls_improvement = sum(calls_improvements) / len(calls_improvements)

            impact_scores = [rec.impact_score for rec in measured_recs if rec.impact_score is not None]
            avg_impact_score = sum(impact_scores) / len(impact_scores) if impact_scores else 0.0
        else:
            avg_calls_improvement = 0.0
            avg_impact_score = 0.0

        return OutcomesSummary(
            total_recommendations=total_recommendations,
            total_implemented=total_implemented,
            total_measured=total_measured,
            total_successful=total_successful,
            success_rate=success_rate,
            average_calls_improvement=avg_calls_improvement,
            average_impact_score=avg_impact_score
        )

    except Exception as e:
        logger.error(f"Error getting outcomes summary: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/outcomes/top-performers")
async def get_top_performing_recommendations(
    limit: int = Query(10, le=50),
    campaign_id: Optional[int] = Query(None),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_user)
):
    """Get top performing recommendations by impact score"""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        query = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.user_id == current_user.id,
            RecommendationFeedback.success == True,
            RecommendationFeedback.impact_score.isnot(None)
        )

        if campaign_id:
            query = query.filter(RecommendationFeedback.campaign_id == campaign_id)

        top_recommendations = query.order_by(
            RecommendationFeedback.impact_score.desc()
        ).limit(limit).all()

        return {
            "status": "success",
            "top_recommendations": [
                {
                    "id": rec.id,
                    "recommendation_type": rec.recommendation_type,
                    "recommendation_text": rec.recommendation_text,
                    "campaign_name": rec.campaign_name,
                    "impact_score": rec.impact_score,
                    "calls_improvement": rec.calls_after - rec.calls_before if rec.calls_after and rec.calls_before else 0,
                    "implementation_date": rec.implementation_date,
                    "measurement_date": rec.measurement_date
                }
                for rec in top_recommendations
            ]
        }

    except Exception as e:
        logger.error(f"Error getting top performers: {e}")
        raise HTTPException(status_code=500, detail=str(e))
