"""
Meta Ads ML API Endpoints

Expose ML predictions, analysis, and training triggers for Meta Ads.
Includes endpoints for:
- Lead prediction
- Fatigue detection
- Demographic optimization
- Creative performance prediction
- Anomaly detection
"""

from datetime import datetime
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_active_user, get_current_organization, OrganizationContext
from app.db.session import get_marketing_db, set_rls_context
from app.models.sqlalchemy_models import User

router = APIRouter(prefix="/meta-ml", tags=["Meta Ads ML"])


# ============================================================
# Request/Response Models
# ============================================================

class LeadPredictionRequest(BaseModel):
    """Request for lead prediction analysis."""
    account_id: Optional[str] = None
    campaign_id: Optional[str] = None
    ad_ids: Optional[List[str]] = None
    lookback_days: int = Field(default=90, ge=7, le=365)


class LeadPredictionResponse(BaseModel):
    """Response for lead prediction analysis."""
    status: str
    account_id: Optional[str] = None
    campaign_id: Optional[str] = None
    period: str
    summary: Dict[str, Any]
    ads: List[Dict[str, Any]]
    recommendations: List[Dict[str, Any]]


class FatigueDetectionRequest(BaseModel):
    """Request for fatigue detection."""
    account_id: Optional[str] = None
    campaign_id: Optional[str] = None
    lookback_days: int = Field(default=30, ge=7, le=90)


class FatigueDetectionResponse(BaseModel):
    """Response for fatigue detection."""
    status: str
    summary: Dict[str, Any]
    ads: List[Dict[str, Any]]
    recommendations: List[Dict[str, Any]]


class DemographicOptimizationRequest(BaseModel):
    """Request for demographic optimization."""
    account_id: Optional[str] = None
    campaign_id: Optional[str] = None
    total_budget: Optional[float] = None
    lookback_days: int = Field(default=30, ge=7, le=90)


class DemographicOptimizationResponse(BaseModel):
    """Response for demographic optimization."""
    status: str
    summary: Dict[str, Any]
    allocations: List[Dict[str, Any]]
    expected_improvement: Dict[str, Any]
    top_recommendations: List[Dict[str, Any]]


class CreativeAnalysisRequest(BaseModel):
    """Request for creative analysis."""
    creative_id: Optional[str] = None
    creative_ids: Optional[List[str]] = None
    account_id: Optional[str] = None
    lookback_days: int = Field(default=30, ge=7, le=90)


class CreativeAnalysisResponse(BaseModel):
    """Response for creative analysis."""
    status: str
    creatives: List[Dict[str, Any]]
    summary: Optional[Dict[str, Any]] = None
    recommendations: Optional[List[Dict[str, Any]]] = None


class AnomalyDetectionRequest(BaseModel):
    """Request for anomaly detection."""
    account_id: Optional[str] = None
    campaign_id: Optional[str] = None
    lookback_days: int = Field(default=30, ge=7, le=90)


class AnomalyDetectionResponse(BaseModel):
    """Response for anomaly detection."""
    status: str
    summary: Dict[str, Any]
    today_status: Dict[str, Any]
    recent_anomalies: List[Dict[str, Any]]
    recommendations: List[Dict[str, Any]]


class TrainingRequest(BaseModel):
    """Request for model training."""
    model_type: str = Field(..., description="Model type: lead, creative, fatigue, demographic, anomaly")
    account_ids: Optional[List[str]] = None
    lookback_days: int = Field(default=120, ge=30, le=365)


class TrainingResponse(BaseModel):
    """Response for model training."""
    task_id: str
    model_type: str
    status: str
    message: str
    timestamp: str


# ============================================================
# Lead Prediction Endpoints
# ============================================================

@router.post("/predict/leads", response_model=LeadPredictionResponse)
async def predict_leads(
    request: LeadPredictionRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Predict lead generation for Meta Ads.

    Analyzes ad performance and predicts expected leads.
    Returns scored ads with recommendations for budget optimization.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Lead prediction request from user {current_user.id}")

    try:
        from app.ml.meta_lead_prediction import (
            MetaLeadPredictionModel,
            MetaLeadFeatureEngineer,
            MetaLeadOptimizationEngine
        )

        # Load model
        model = MetaLeadPredictionModel()
        try:
            model.load()
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="Lead prediction model not trained. Please train the model first."
            )

        # Create optimization engine
        engine = MetaLeadOptimizationEngine(db, model)

        # Analyze based on request type
        if request.campaign_id:
            result = engine.analyze_campaign_ads(
                campaign_id=request.campaign_id,
                lookback_days=request.lookback_days
            )
        elif request.account_id:
            result = engine.analyze_account_ads(
                account_id=request.account_id,
                lookback_days=request.lookback_days
            )
        else:
            # Get first available account
            engineer = MetaLeadFeatureEngineer(db)
            accounts = engineer.get_account_list()
            if not accounts:
                raise HTTPException(status_code=404, detail="No Meta Ads accounts found")

            result = engine.analyze_account_ads(
                account_id=accounts[0]['account_id'],
                lookback_days=request.lookback_days
            )

        if result.get('status') == 'no_data':
            raise HTTPException(status_code=404, detail=result.get('message', 'No data found'))

        return LeadPredictionResponse(**result)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Lead prediction error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/predict/leads/accounts")
async def get_available_accounts(
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Get list of Meta Ads accounts available for analysis.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        from app.ml.meta_lead_prediction import MetaLeadFeatureEngineer

        engineer = MetaLeadFeatureEngineer(db)
        accounts = engineer.get_account_list()

        return {
            "status": "success",
            "accounts": accounts,
            "count": len(accounts)
        }

    except Exception as e:
        logger.error(f"Error fetching accounts: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Fatigue Detection Endpoints
# ============================================================

@router.post("/detect/fatigue", response_model=FatigueDetectionResponse)
async def detect_fatigue(
    request: FatigueDetectionRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Detect ad fatigue in Meta Ads.

    Identifies ads showing fatigue signs (high frequency, declining CTR).
    Returns fatigue probability and recommendations for each ad.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Fatigue detection request from user {current_user.id}")

    try:
        from app.ml.meta_fatigue_detection import (
            MetaFatigueDetector,
            MetaFatigueAnalyzer
        )

        # Load model
        detector = MetaFatigueDetector()
        try:
            detector.load()
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="Fatigue detection model not trained. Please train the model first."
            )

        analyzer = MetaFatigueAnalyzer(db, detector)

        if request.campaign_id:
            result = analyzer.analyze_campaign_fatigue(
                campaign_id=request.campaign_id,
                lookback_days=request.lookback_days
            )
        elif request.account_id:
            result = analyzer.analyze_account_fatigue(
                account_id=request.account_id,
                lookback_days=request.lookback_days
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Either account_id or campaign_id is required"
            )

        if result.get('status') == 'no_data':
            raise HTTPException(status_code=404, detail=result.get('message', 'No data found'))

        return FatigueDetectionResponse(**result)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Fatigue detection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Demographic Optimization Endpoints
# ============================================================

@router.post("/optimize/demographics", response_model=DemographicOptimizationResponse)
async def optimize_demographics(
    request: DemographicOptimizationRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Get demographic budget optimization recommendations.

    Analyzes performance by age/gender segments and recommends
    budget reallocation to improve efficiency.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Demographic optimization request from user {current_user.id}")

    try:
        from app.ml.meta_demographic_optimizer import (
            MetaDemographicOptimizer,
            MetaDemographicAnalyzer
        )

        optimizer = MetaDemographicOptimizer()
        analyzer = MetaDemographicAnalyzer(db, optimizer)

        if request.campaign_id:
            result = analyzer.analyze_campaign_demographics(
                campaign_id=request.campaign_id,
                lookback_days=request.lookback_days,
                total_budget=request.total_budget
            )
        elif request.account_id:
            result = analyzer.analyze_account_demographics(
                account_id=request.account_id,
                lookback_days=request.lookback_days,
                total_budget=request.total_budget
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Either account_id or campaign_id is required"
            )

        if result.get('status') == 'no_data':
            raise HTTPException(status_code=404, detail=result.get('message', 'No data found'))

        # Format response
        allocation = result.get('allocation', {})
        return DemographicOptimizationResponse(
            status='success',
            summary=result.get('summary', {}),
            allocations=allocation.get('allocations', []),
            expected_improvement=allocation.get('expected_improvement', {}),
            top_recommendations=allocation.get('top_recommendations', [])
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Demographic optimization error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Creative Performance Endpoints
# ============================================================

@router.post("/predict/creative", response_model=CreativeAnalysisResponse)
async def predict_creative_performance(
    request: CreativeAnalysisRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Predict creative performance.

    Analyzes creative features (text, image) to predict CTR and CPL.
    Returns performance scores and recommendations.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Creative prediction request from user {current_user.id}")

    try:
        from app.ml.meta_creative_prediction import (
            MetaCreativePerformanceModel,
            MetaCreativeAnalyzer
        )

        model = MetaCreativePerformanceModel()
        try:
            model.load()
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="Creative performance model not trained. Please train the model first."
            )

        analyzer = MetaCreativeAnalyzer(db, model)

        if request.creative_id:
            result = analyzer.analyze_creative(request.creative_id)
            return CreativeAnalysisResponse(
                status=result['status'],
                creatives=[result] if result['status'] == 'success' else []
            )

        elif request.creative_ids:
            result = analyzer.compare_creatives(request.creative_ids)
            return CreativeAnalysisResponse(
                status=result['status'],
                creatives=result.get('creatives', []),
                recommendations=[{'message': result.get('recommendation')}] if result.get('recommendation') else []
            )

        elif request.account_id:
            result = analyzer.analyze_account_creatives(
                account_id=request.account_id,
                lookback_days=request.lookback_days
            )
            return CreativeAnalysisResponse(
                status=result['status'],
                creatives=result.get('creatives', []),
                summary=result.get('summary'),
                recommendations=result.get('top_recommendations', [])
            )

        else:
            raise HTTPException(
                status_code=400,
                detail="Either creative_id, creative_ids, or account_id is required"
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Creative prediction error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Anomaly Detection Endpoints
# ============================================================

@router.post("/detect/anomalies", response_model=AnomalyDetectionResponse)
async def detect_anomalies(
    request: AnomalyDetectionRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Detect performance anomalies in Meta Ads.

    Identifies unusual patterns in spend, CTR, CPL, and other metrics.
    Returns anomalous days and recommendations.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    logger.info(f"Anomaly detection request from user {current_user.id}")

    try:
        from app.ml.meta_anomaly_detection import (
            MetaAnomalyDetector,
            MetaAnomalyAnalyzer
        )

        detector = MetaAnomalyDetector()
        try:
            detector.load()
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="Anomaly detection model not trained. Please train the model first."
            )

        analyzer = MetaAnomalyAnalyzer(db, detector)

        if request.campaign_id:
            result = analyzer.analyze_campaign_anomalies(
                campaign_id=request.campaign_id,
                lookback_days=request.lookback_days
            )
        elif request.account_id:
            result = analyzer.analyze_account_anomalies(
                account_id=request.account_id,
                lookback_days=request.lookback_days
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Either account_id or campaign_id is required"
            )

        if result.get('status') == 'no_data':
            raise HTTPException(status_code=404, detail=result.get('message', 'No data found'))

        return AnomalyDetectionResponse(
            status='success',
            summary=result.get('summary', {}),
            today_status=result.get('today_status', {}),
            recent_anomalies=result.get('recent_anomalies', result.get('anomalies', [])),
            recommendations=result.get('recommendations', [])
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Anomaly detection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/detect/anomalies/today/{account_id}")
async def check_today_anomalies(
    account_id: str,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Quick check of today's metrics for anomalies.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        from app.ml.meta_anomaly_detection import (
            MetaAnomalyDetector,
            MetaAnomalyAnalyzer
        )

        detector = MetaAnomalyDetector()
        try:
            detector.load()
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="Anomaly detection model not trained"
            )

        analyzer = MetaAnomalyAnalyzer(db, detector)
        result = analyzer.check_today(account_id)

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Today anomaly check error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Model Training Endpoints
# ============================================================

@router.post("/train/{model_type}", response_model=TrainingResponse)
async def trigger_training(
    model_type: str,
    background_tasks: BackgroundTasks,
    request: Optional[TrainingRequest] = None,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Trigger model training.

    Available model types:
    - lead: Lead prediction model
    - creative: Creative performance model
    - fatigue: Fatigue detection model
    - demographic: Demographic optimizer
    - anomaly: Anomaly detection model
    - all: Train all models
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    valid_types = ['lead', 'creative', 'fatigue', 'demographic', 'anomaly', 'all']
    if model_type not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model type. Must be one of: {', '.join(valid_types)}"
        )

    logger.info(f"Training request for {model_type} model from user {current_user.id}")

    try:
        # Queue Celery task
        from app.workers.meta_ml_tasks import train_meta_model, retrain_all_meta_models

        if model_type == 'all':
            task = retrain_all_meta_models.delay()
        else:
            lookback_days = request.lookback_days if request else 120
            account_ids = request.account_ids if request else None
            task = train_meta_model.delay(model_type, lookback_days, account_ids)

        return TrainingResponse(
            task_id=task.id,
            model_type=model_type,
            status="queued",
            message=f"Training task for {model_type} model has been queued",
            timestamp=datetime.now().isoformat()
        )

    except Exception as e:
        logger.error(f"Failed to queue training task: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to queue task: {str(e)}")


@router.get("/train/status/{task_id}")
async def get_training_status(
    task_id: str,
    current_user: User = Depends(get_current_active_user)
):
    """
    Get the status of a training task.
    """
    try:
        from app.workers.celery_app import celery_app

        task = celery_app.AsyncResult(task_id)

        return {
            "task_id": task_id,
            "status": task.status,
            "result": task.result if task.ready() else None,
            "info": task.info if hasattr(task, 'info') else None,
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Error getting task status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Model Info Endpoints
# ============================================================

@router.get("/models/status")
async def get_models_status(
    current_user: User = Depends(get_current_active_user)
):
    """
    Get status of all Meta ML models.

    Returns which models are trained and available.
    """
    import os

    models_dir = "./models"
    status = {}

    model_dirs = [
        ('lead', 'meta_lead_prediction'),
        ('creative', 'meta_creative_prediction'),
        ('fatigue', 'meta_fatigue_detection'),
        ('demographic', 'meta_demographic_optimizer'),
        ('anomaly', 'meta_anomaly_detection')
    ]

    for name, dir_name in model_dirs:
        model_path = os.path.join(models_dir, dir_name)
        if os.path.exists(model_path):
            files = os.listdir(model_path)
            status[name] = {
                'trained': len(files) > 0,
                'files': files,
                'path': model_path
            }
        else:
            status[name] = {
                'trained': False,
                'files': [],
                'path': model_path
            }

    return {
        "status": "success",
        "models": status,
        "timestamp": datetime.now().isoformat()
    }
