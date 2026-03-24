import json
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_api_key_audited
from app.core.task_manager import example_ml_task
from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/ml", tags=["Machine Learning"])


class MLTaskRequest(BaseModel):
    """Request model for ML tasks"""
    task_type: str
    parameters: Dict[str, Any] = {}


class MLTaskResponse(BaseModel):
    """Response model for ML tasks"""
    task_id: str
    status: str
    message: str
    timestamp: str


@router.post("/train", response_model=MLTaskResponse)
async def trigger_model_training(
    request: MLTaskRequest,
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Trigger model training task

    This endpoint will start a Celery task to train ML models
    based on the task_type and parameters provided.
    """
    logger.info(f"Received ML training request: {request.task_type}")

    try:
        # Trigger Celery task
        task = example_ml_task.delay()

        return MLTaskResponse(
            task_id=task.id,
            status="started",
            message=f"Training task started for {request.task_type}",
            timestamp=datetime.now().isoformat()
        )
    except Exception as e:
        logger.error(f"Failed to start ML task: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to start task: {str(e)}")


@router.get("/predict")
async def get_predictions(
    campaign_id: int,
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get ML predictions for a campaign

    This is a placeholder endpoint - implement your prediction logic here.
    """
    logger.info(f"Fetching predictions for campaign {campaign_id}")

    return {
        "campaign_id": campaign_id,
        "predictions": {
            "predicted_conversions": 0.0,
            "predicted_cost": 0.0,
            "predicted_roas": 0.0,
            "confidence": 0.0
        },
        "model_version": "v0.1.0",
        "timestamp": datetime.now().isoformat()
    }


@router.get("/task/{task_id}")
async def get_task_status(
    task_id: str,
    api_key: str = Depends(get_api_key_audited)
):
    """
    Get the status of a running ML task
    """
    from app.core.task_manager import celery_app

    task = celery_app.AsyncResult(task_id)

    return {
        "task_id": task_id,
        "status": task.status,
        "result": task.result if task.ready() else None,
        "timestamp": datetime.now().isoformat()
    }


# ---------------------------------------------------------------------------
# ML Learning Quality Metrics (Task 6.1)
# ---------------------------------------------------------------------------

@router.get("/quality/metrics")
async def get_learning_quality_metrics(
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    source: str = Query("auto", description="'redis' for cached, 'live' for fresh query, 'auto' tries Redis first"),
):
    """
    Get ML learning quality metrics.

    Returns acceptance rate, impact scores, success rate, and week-over-week
    trends computed from recommendation_feedback data.

    - source=auto (default): Returns cached Redis data if available, falls back to live query
    - source=redis: Only returns cached data (fast, may be up to 7 days stale)
    - source=live: Always queries the database fresh (slower, always current)
    """
    if source in ("auto", "redis"):
        cached = _get_cached_metrics()
        if cached:
            cached["source"] = "redis"
            return cached
        if source == "redis":
            raise HTTPException(
                status_code=404,
                detail="No cached quality metrics available. Run the weekly evaluation task first or use source=live.",
            )

    # Live computation
    metrics = _compute_live_metrics(db)
    metrics["source"] = "live"
    return metrics


@router.get("/quality/history")
async def get_learning_quality_history(
    api_key: str = Depends(get_api_key_audited),
    ctx: TenantContext = Depends(get_tenant_context),
    limit: int = Query(12, ge=1, le=52, description="Number of weekly evaluations to return"),
):
    """
    Get historical ML quality evaluations (up to 12 weeks / ~3 months).

    Returns a list of weekly evaluation snapshots stored by the Celery task.
    """
    try:
        from app.core.config import settings
        import redis

        r = redis.from_url(settings.REDIS_URL)
        history_raw = r.lrange("ml_quality:history", 0, limit - 1)

        if not history_raw:
            return {"history": [], "count": 0}

        history = [json.loads(entry) for entry in history_raw]
        return {"history": history, "count": len(history)}

    except Exception as e:
        logger.warning(f"Failed to read quality history from Redis: {e}")
        raise HTTPException(status_code=503, detail="Quality history unavailable (Redis error)")


@router.post("/quality/evaluate")
async def trigger_quality_evaluation(
    api_key: str = Depends(get_api_key_audited),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Manually trigger a learning quality evaluation.

    Useful for testing or on-demand checks outside the weekly schedule.
    """
    from app.workers.learning_quality_tasks import evaluate_learning_quality

    task = evaluate_learning_quality.delay()

    return {
        "task_id": task.id,
        "status": "started",
        "message": "Learning quality evaluation started",
        "timestamp": datetime.now().isoformat(),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_cached_metrics() -> Optional[dict]:
    """Try to read the latest evaluation from Redis."""
    try:
        from app.core.config import settings
        import redis

        r = redis.from_url(settings.REDIS_URL)
        raw = r.get("ml_quality:latest")
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning(f"Redis read failed for quality metrics: {e}")
    return None


def _compute_live_metrics(db: Session) -> dict:
    """Compute quality metrics on-the-fly from the database."""
    now = datetime.utcnow()
    current_start = now - timedelta(days=7)
    previous_start = current_start - timedelta(days=7)

    current = _query_period(db, current_start, now)
    previous = _query_period(db, previous_start, current_start)

    def _pct_change(cur, prev):
        if prev == 0:
            return 0.0
        return (cur - prev) / abs(prev)

    return {
        "evaluated_at": now.isoformat(),
        "current_period": {
            "start": current_start.isoformat(),
            "end": now.isoformat(),
            **current,
        },
        "previous_period": {
            "start": previous_start.isoformat(),
            "end": current_start.isoformat(),
            **previous,
        },
        "comparison": {
            "acceptance_rate_change": _pct_change(current["acceptance_rate"], previous["acceptance_rate"]),
            "avg_impact_score_change": _pct_change(current["avg_impact_score"], previous["avg_impact_score"]),
            "success_rate_change": _pct_change(current["success_rate"], previous["success_rate"]),
            "total_recommendations_change": _pct_change(current["total_recommendations"], previous["total_recommendations"]),
        },
    }


def _query_period(db: Session, start_date: datetime, end_date: datetime) -> dict:
    """Query recommendation_feedback for a single period."""
    # Overall counts
    row = db.execute(text("""
        SELECT
            COUNT(*) AS total,
            COUNT(CASE WHEN feedback_status IN ('implemented', 'measuring') THEN 1 END) AS implemented,
            COUNT(CASE WHEN feedback_status = 'rejected' THEN 1 END) AS rejected,
            COUNT(CASE WHEN measurement_date IS NOT NULL THEN 1 END) AS measured,
            COUNT(CASE WHEN success = true THEN 1 END) AS successful,
            COALESCE(AVG(CASE WHEN measurement_date IS NOT NULL THEN impact_score END), 0) AS avg_impact,
            COALESCE(AVG(confidence_score), 0) AS avg_confidence
        FROM recommendation_feedback
        WHERE created_at >= :start_date AND created_at < :end_date
    """), {"start_date": start_date, "end_date": end_date}).fetchone()

    total = int(row[0] or 0)
    implemented = int(row[1] or 0)
    rejected = int(row[2] or 0)
    measured = int(row[3] or 0)
    successful = int(row[4] or 0)

    decided = implemented + rejected

    # Breakdown by recommendation_type (matches Celery task output shape)
    type_rows = db.execute(text("""
        SELECT
            recommendation_type,
            COUNT(*) AS total,
            COUNT(CASE WHEN feedback_status IN ('implemented', 'measuring') THEN 1 END) AS implemented,
            COUNT(CASE WHEN feedback_status = 'rejected' THEN 1 END) AS rejected,
            COUNT(CASE WHEN measurement_date IS NOT NULL THEN 1 END) AS measured,
            COUNT(CASE WHEN success = true THEN 1 END) AS successful,
            COALESCE(AVG(CASE WHEN measurement_date IS NOT NULL THEN impact_score END), 0) AS avg_impact
        FROM recommendation_feedback
        WHERE created_at >= :start_date AND created_at < :end_date
        GROUP BY recommendation_type
        ORDER BY COUNT(*) DESC
    """), {"start_date": start_date, "end_date": end_date}).fetchall()

    by_type = {}
    for tr in type_rows:
        t_decided = int(tr[2] or 0) + int(tr[3] or 0)
        t_measured = int(tr[4] or 0)
        by_type[tr[0]] = {
            "total": int(tr[1] or 0),
            "implemented": int(tr[2] or 0),
            "rejected": int(tr[3] or 0),
            "measured": t_measured,
            "successful": int(tr[5] or 0),
            "acceptance_rate": (int(tr[2] or 0) / t_decided) if t_decided > 0 else 0.0,
            "success_rate": (int(tr[5] or 0) / t_measured) if t_measured > 0 else 0.0,
            "avg_impact_score": float(tr[6] or 0),
        }

    return {
        "total_recommendations": total,
        "implemented_count": implemented,
        "rejected_count": rejected,
        "measured_count": measured,
        "successful_count": successful,
        "acceptance_rate": (implemented / decided) if decided > 0 else 0.0,
        "avg_impact_score": float(row[5] or 0),
        "success_rate": (successful / measured) if measured > 0 else 0.0,
        "avg_confidence": float(row[6] or 0),
        "by_type": by_type,
        "evaluable": decided >= 5,
    }
