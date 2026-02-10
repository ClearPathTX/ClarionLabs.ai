from datetime import datetime
from typing import Dict, Any

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_api_key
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
    api_key: str = Depends(get_api_key),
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
    api_key: str = Depends(get_api_key),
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
    api_key: str = Depends(get_api_key)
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
