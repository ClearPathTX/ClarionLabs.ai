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

from app.core.security import get_current_active_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Predict lead generation for Meta Ads.

    Analyzes ad performance and predicts expected leads.
    Returns scored ads with recommendations for budget optimization.
    """
    logger.info(f"Lead prediction request from user {current_user.id}")

    try:
        from app.ml.meta_lead_prediction import (
            MetaLeadPredictionModel,
            MetaLeadFeatureEngineer,
            MetaLeadOptimizationEngine
        )

        # Route to correct version (A/B test or active version)
        model = MetaLeadPredictionModel()
        version_id_used = None
        ab_test_id_used = None
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            routing_key = str(request.account_id or request.campaign_id or current_user.id)
            router_inst = PredictionRouter(db)
            version_id_used, ab_test_id_used = router_inst.get_version_for_request("lead", routing_key)
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("lead", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    model.regressor = pkls.get("regressor")
                    model.feature_columns = pkls.get("feature_columns", model.FEATURE_COLUMNS)
                    model.label_encoders = pkls.get("label_encoders", {})
                    version_loaded = True
        except Exception as route_err:
            # Per Fix #4: this fallback is how the 8-week creative outage
            # went undetected — debug logs aren't shipped, so silent
            # registry failures masqueraded as success. Surface as WARNING.
            logger.warning(f"PredictionRouter unavailable, using legacy load: {route_err}")
        if not version_loaded:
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

        # Log aggregate prediction for A/B test tracking
        # Use sum of model's predicted_leads (ML output), not actual historical total.
        # Back-fill task will populate actual_value 7 days later for MAE comparison.
        if version_id_used:
            try:
                from app.ml.model_registry import ABTestManager
                predicted_total = sum(
                    float(ad.get("predicted_leads", 0)) for ad in result.get("ads", [])
                )
                ABTestManager(db).log_prediction(
                    ab_test_id=ab_test_id_used,
                    model_version_id=version_id_used,
                    model_type="lead",
                    prediction_value=predicted_total,
                    user_id=current_user.id,
                    account_id=request.account_id,
                    campaign_id=request.campaign_id,
                )
            except Exception as log_err:
                logger.debug(f"Prediction log failed (non-fatal): {log_err}")

        return LeadPredictionResponse(**result)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Lead prediction error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/predict/leads/accounts")
async def get_available_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get list of Meta Ads accounts available for analysis.
    """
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Detect ad fatigue in Meta Ads.

    Identifies ads showing fatigue signs (high frequency, declining CTR).
    Returns fatigue probability and recommendations for each ad.
    """
    logger.info(f"Fatigue detection request from user {current_user.id}")

    try:
        from app.ml.meta_fatigue_detection import (
            MetaFatigueDetector,
            MetaFatigueAnalyzer
        )

        # Route to correct version (A/B test or active version)
        detector = MetaFatigueDetector()
        version_id_used = None
        ab_test_id_used = None
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            routing_key = str(request.account_id or request.campaign_id or current_user.id)
            router_inst = PredictionRouter(db)
            version_id_used, ab_test_id_used = router_inst.get_version_for_request("fatigue", routing_key)
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("fatigue", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    detector.classifier = pkls.get("classifier")
                    detector.feature_columns = pkls.get("feature_columns", detector.feature_columns)
                    version_loaded = True
        except Exception as route_err:
            # Per Fix #4: this fallback is how the 8-week creative outage
            # went undetected — debug logs aren't shipped, so silent
            # registry failures masqueraded as success. Surface as WARNING.
            logger.warning(f"PredictionRouter unavailable, using legacy load: {route_err}")
        if not version_loaded:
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

        # Log aggregate prediction for A/B test tracking
        if version_id_used:
            try:
                from app.ml.model_registry import ABTestManager
                fatigued = sum(
                    1 for ad in result.get("ads", []) if ad.get("is_fatigued")
                )
                ABTestManager(db).log_prediction(
                    ab_test_id=ab_test_id_used,
                    model_version_id=version_id_used,
                    model_type="fatigue",
                    prediction_value=float(fatigued),
                    user_id=current_user.id,
                    account_id=request.account_id,
                    campaign_id=request.campaign_id,
                )
            except Exception as log_err:
                logger.debug(f"Prediction log failed (non-fatal): {log_err}")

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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get demographic budget optimization recommendations.

    Analyzes performance by age/gender segments and recommends
    budget reallocation to improve efficiency.
    """
    logger.info(f"Demographic optimization request from user {current_user.id}")

    try:
        from app.ml.meta_demographic_optimizer import (
            MetaDemographicOptimizer,
            MetaDemographicAnalyzer
        )

        # Route to correct version (A/B test or active version)
        optimizer = MetaDemographicOptimizer()
        version_id_used = None
        ab_test_id_used = None
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            routing_key = str(request.account_id or request.campaign_id or current_user.id)
            router_inst = PredictionRouter(db)
            version_id_used, ab_test_id_used = router_inst.get_version_for_request("demographic", routing_key)
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("demographic", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    optimizer.scaler = pkls.get("scaler", optimizer.scaler)
                    optimizer.segment_clusters = pkls.get("segment_clusters")
                    optimizer.cluster_model = pkls.get("cluster_model")
                    version_loaded = True
        except Exception as route_err:
            # Per Fix #4: this fallback is how the 8-week creative outage
            # went undetected — debug logs aren't shipped, so silent
            # registry failures masqueraded as success. Surface as WARNING.
            logger.warning(f"PredictionRouter unavailable, using legacy load: {route_err}")
        if not version_loaded:
            try:
                optimizer.load()
            except Exception:
                pass  # Demographic optimizer can function without pre-trained clusters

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

        # Log aggregate prediction for A/B test tracking
        if version_id_used:
            try:
                from app.ml.model_registry import ABTestManager
                n_segments = len(result.get("allocation", {}).get("allocations", []))
                ABTestManager(db).log_prediction(
                    ab_test_id=ab_test_id_used,
                    model_version_id=version_id_used,
                    model_type="demographic",
                    prediction_value=float(n_segments),
                    user_id=current_user.id,
                    account_id=request.account_id,
                    campaign_id=request.campaign_id,
                )
            except Exception as log_err:
                logger.debug(f"Prediction log failed (non-fatal): {log_err}")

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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Predict creative performance.

    Analyzes creative features (text, image) to predict CTR and CPL.
    Returns performance scores and recommendations.
    """
    logger.info(f"Creative prediction request from user {current_user.id}")

    try:
        from app.ml.meta_creative_prediction import (
            MetaCreativePerformanceModel,
            MetaCreativeAnalyzer
        )

        # Route to correct version (A/B test or active version)
        model = MetaCreativePerformanceModel()
        version_id_used = None
        ab_test_id_used = None
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            routing_key = str(request.account_id or request.creative_id or current_user.id)
            router_inst = PredictionRouter(db)
            version_id_used, ab_test_id_used = router_inst.get_version_for_request("creative", routing_key)
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("creative", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    model.ctr_model = pkls.get("ctr_model")
                    model.cpl_model = pkls.get("cpl_model")
                    model.label_encoders = pkls.get("label_encoders", {})
                    model.feature_columns = pkls.get("feature_columns")
                    version_loaded = True
        except Exception as route_err:
            # Per Fix #4: this fallback is how the 8-week creative outage
            # went undetected — debug logs aren't shipped, so silent
            # registry failures masqueraded as success. Surface as WARNING.
            logger.warning(f"PredictionRouter unavailable, using legacy load: {route_err}")
        if not version_loaded:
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
            # Log aggregate prediction for A/B test tracking
            if version_id_used:
                try:
                    from app.ml.model_registry import ABTestManager
                    avg_ctr = result.get("summary", {}).get("avg_ctr", 0)
                    ABTestManager(db).log_prediction(
                        ab_test_id=ab_test_id_used,
                        model_version_id=version_id_used,
                        model_type="creative",
                        prediction_value=float(avg_ctr or 0),
                        user_id=current_user.id,
                        account_id=request.account_id,
                    )
                except Exception as log_err:
                    logger.debug(f"Prediction log failed (non-fatal): {log_err}")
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Detect performance anomalies in Meta Ads.

    Identifies unusual patterns in spend, CTR, CPL, and other metrics.
    Returns anomalous days and recommendations.
    """
    logger.info(f"Anomaly detection request from user {current_user.id}")

    try:
        from app.ml.meta_anomaly_detection import (
            MetaAnomalyDetector,
            MetaAnomalyAnalyzer
        )

        # Route to correct version (A/B test or active version)
        detector = MetaAnomalyDetector()
        version_id_used = None
        ab_test_id_used = None
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            routing_key = str(request.account_id or request.campaign_id or current_user.id)
            router_inst = PredictionRouter(db)
            version_id_used, ab_test_id_used = router_inst.get_version_for_request("anomaly", routing_key)
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("anomaly", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    detector.isolation_forest = pkls.get("isolation_forest")
                    detector.scaler = pkls.get("scaler", detector.scaler)
                    detector.baseline_stats = pkls.get("baseline_stats")
                    detector.dbscan_params = pkls.get("dbscan_params", {})
                    version_loaded = True
        except Exception as route_err:
            # Per Fix #4: this fallback is how the 8-week creative outage
            # went undetected — debug logs aren't shipped, so silent
            # registry failures masqueraded as success. Surface as WARNING.
            logger.warning(f"PredictionRouter unavailable, using legacy load: {route_err}")
        if not version_loaded:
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

        # Log aggregate prediction for A/B test tracking
        if version_id_used:
            try:
                from app.ml.model_registry import ABTestManager
                anomaly_count = len(result.get("recent_anomalies", result.get("anomalies", [])))
                ABTestManager(db).log_prediction(
                    ab_test_id=ab_test_id_used,
                    model_version_id=version_id_used,
                    model_type="anomaly",
                    prediction_value=float(anomaly_count),
                    user_id=current_user.id,
                    account_id=request.account_id,
                    campaign_id=request.campaign_id,
                )
            except Exception as log_err:
                logger.debug(f"Prediction log failed (non-fatal): {log_err}")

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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Quick check of today's metrics for anomalies.
    """
    try:
        from app.ml.meta_anomaly_detection import (
            MetaAnomalyDetector,
            MetaAnomalyAnalyzer
        )

        # Route to correct version (mirrors POST /detect/anomalies).
        # Without this, the quick-check served a stale 1.10.0-on-disk
        # detector forever, ignoring registry activations and A/B tests.
        detector = MetaAnomalyDetector()
        version_loaded = False
        try:
            from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
            router_inst = PredictionRouter(db)
            version_id_used, _ab_test_id = router_inst.get_version_for_request(
                "anomaly", account_id
            )
            if version_id_used:
                from app.models.sqlalchemy_models import MLModelVersion
                vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
                if vrow:
                    mgr = UnifiedModelVersionManager("anomaly", db)
                    pkls, _ = mgr.load_version(version_string=vrow.version_string)
                    detector.isolation_forest = pkls.get("isolation_forest")
                    detector.scaler = pkls.get("scaler", detector.scaler)
                    detector.baseline_stats = pkls.get("baseline_stats")
                    detector.dbscan_params = pkls.get("dbscan_params", {})
                    version_loaded = True
        except Exception as route_err:
            logger.warning(
                f"PredictionRouter unavailable, using legacy load: {route_err}"
            )

        if not version_loaded:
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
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
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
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
# Model Versioning Endpoints
# ============================================================

class CompareVersionsRequest(BaseModel):
    """Request to compare two model versions."""
    version_id_a: int = Field(..., description="First version ID")
    version_id_b: int = Field(..., description="Second version ID")


@router.get("/versions/{model_type}")
async def list_model_versions(
    model_type: str,
    status: Optional[str] = None,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    List all registered versions of a model type.

    Optional ?status= filter: registered | active | archived | deprecated
    """
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager(model_type, db)
        versions = mgr.list_versions(status=status, limit=limit)
        return {
            "model_type": model_type,
            "versions": [
                {
                    "id": v.id,
                    "version_string": v.version_string,
                    "status": v.status,
                    "is_active": v.is_active,
                    "metrics": v.metrics,
                    "training_completed_at": v.training_completed_at.isoformat() if v.training_completed_at else None,
                    "training_duration_seconds": v.training_duration_seconds,
                    "feedback_source": v.feedback_source,
                    "notes": v.notes,
                    "created_at": v.created_at.isoformat() if v.created_at else None,
                }
                for v in versions
            ],
            "count": len(versions),
        }
    except Exception as e:
        logger.error(f"Error listing versions for {model_type}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/versions/{model_type}/{version_id}/activate")
async def activate_model_version(
    model_type: str,
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Promote a specific version to active (production).

    Previous active version is automatically archived.
    Superuser only.
    """
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Superuser required to activate model versions")
    try:
        from app.ml.model_registry import UnifiedModelVersionManager
        mgr = UnifiedModelVersionManager(model_type, db)
        version = mgr.activate_version(version_id)
        logger.info(f"User {current_user.id} activated {model_type} v{version.version_string}")
        return {
            "status": "activated",
            "model_type": model_type,
            "version_id": version.id,
            "version_string": version.version_string,
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error activating version {version_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/versions/compare")
async def compare_model_versions(
    request: CompareVersionsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Compare metrics between two model versions.

    Returns side-by-side metrics and improvement percentages
    (positive = version_b is better than version_a).
    """
    try:
        from app.models.sqlalchemy_models import MLModelVersion
        from app.ml.model_registry import UnifiedModelVersionManager

        va = db.query(MLModelVersion).filter_by(id=request.version_id_a).first()
        vb = db.query(MLModelVersion).filter_by(id=request.version_id_b).first()

        if not va:
            raise HTTPException(status_code=404, detail=f"Version id={request.version_id_a} not found")
        if not vb:
            raise HTTPException(status_code=404, detail=f"Version id={request.version_id_b} not found")
        if va.model_type != vb.model_type:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot compare versions of different model types: "
                    f"id={va.id} is '{va.model_type}', id={vb.id} is '{vb.model_type}'"
                )
            )

        mgr = UnifiedModelVersionManager(va.model_type, db)
        return mgr.compare_versions(request.version_id_a, request.version_id_b)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error comparing versions: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# A/B Testing Endpoints
# ============================================================

class CreateABTestRequest(BaseModel):
    """Request to create a new A/B test."""
    model_type: str = Field(..., description="Model type being tested")
    test_name: str = Field(..., description="Human-readable test name")
    control_version_id: int = Field(..., description="ID of the control (current) version")
    treatment_version_id: int = Field(..., description="ID of the treatment (new) version")
    split_pct: int = Field(default=50, ge=1, le=99, description="% of traffic sent to treatment")
    split_rule: str = Field(default="random", description="random | by_user_id | by_account_id")
    primary_metric: str = Field(default="mae", description="mae | rmse | r2 | auc | f1")
    min_sample_size: int = Field(default=100, ge=10, description="Min predictions per arm before concluding")
    description: str = Field(default="")
    notes: str = Field(default="")


@router.post("/ab-tests")
async def create_ab_test(
    request: CreateABTestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Create a new A/B test between two model versions (in 'draft' status).

    Start it explicitly via POST /ab-tests/{id}/start.
    """
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Superuser required to create A/B tests")
    try:
        from app.ml.model_registry import ABTestManager
        mgr = ABTestManager(db)
        test = mgr.create_test(
            model_type=request.model_type,
            test_name=request.test_name,
            control_version_id=request.control_version_id,
            treatment_version_id=request.treatment_version_id,
            split_pct=request.split_pct,
            split_rule=request.split_rule,
            primary_metric=request.primary_metric,
            min_sample_size=request.min_sample_size,
            description=request.description,
            notes=request.notes,
            created_by_user_id=current_user.id,
        )
        return {
            "test_id": test.id,
            "test_name": test.test_name,
            "status": test.status,
            "model_type": test.model_type,
            "control_version_id": test.control_version_id,
            "treatment_version_id": test.treatment_version_id,
            "treatment_split_pct": test.treatment_split_pct,
        }
    except Exception as e:
        logger.error(f"Error creating A/B test: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ab-tests")
async def list_ab_tests(
    model_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    List A/B tests, optionally filtered by model_type and/or status.
    """
    try:
        from app.ml.model_registry import ABTestManager
        mgr = ABTestManager(db)
        tests = mgr.list_tests(model_type=model_type, status=status, limit=limit)
        return {
            "tests": [
                {
                    "id": t.id,
                    "test_name": t.test_name,
                    "model_type": t.model_type,
                    "status": t.status,
                    "control_version_id": t.control_version_id,
                    "treatment_version_id": t.treatment_version_id,
                    "treatment_split_pct": t.treatment_split_pct,
                    "primary_metric": t.primary_metric,
                    "started_at": t.started_at.isoformat() if t.started_at else None,
                    "ended_at": t.ended_at.isoformat() if t.ended_at else None,
                    "p_value": t.p_value,
                    "is_statistically_significant": t.is_statistically_significant,
                    "improvement_pct": (
                        round((t.control_mean - t.treatment_mean) / t.control_mean * 100, 2)
                        if t.control_mean and t.treatment_mean and t.control_mean > 0
                        else None
                    ),
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                }
                for t in tests
            ],
            "count": len(tests),
        }
    except Exception as e:
        logger.error(f"Error listing A/B tests: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ab-tests/{test_id}/start")
async def start_ab_test(
    test_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Start routing traffic through the A/B test. Moves status draft → running."""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Superuser required")
    try:
        from app.ml.model_registry import ABTestManager
        test = ABTestManager(db).start_test(test_id)
        return {"test_id": test.id, "status": test.status, "started_at": test.started_at.isoformat()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error starting A/B test {test_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ab-tests/{test_id}/stop")
async def stop_ab_test(
    test_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Stop the A/B test. Moves status running → completed."""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Superuser required")
    try:
        from app.ml.model_registry import ABTestManager
        test = ABTestManager(db).stop_test(test_id)
        return {"test_id": test.id, "status": test.status, "ended_at": test.ended_at.isoformat()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error stopping A/B test {test_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ab-tests/{test_id}/cancel")
async def cancel_ab_test(
    test_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Cancel an A/B test (any status → cancelled)."""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Superuser required")
    try:
        from app.ml.model_registry import ABTestManager
        test = ABTestManager(db).cancel_test(test_id)
        return {"test_id": test.id, "status": test.status}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error cancelling A/B test {test_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ab-tests/{test_id}/results")
async def get_ab_test_results(
    test_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Compute A/B test results including per-arm MAE/RMSE and Welch t-test.

    Requires actual_value to be back-filled on prediction logs (done by
    the ML feedback loop).  Returns a recommendation string.
    """
    try:
        from app.ml.model_registry import ABTestManager
        return ABTestManager(db).get_test_results(test_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error computing A/B test results for {test_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Model Info Endpoints
# ============================================================

@router.get("/models/status")
async def get_models_status(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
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
