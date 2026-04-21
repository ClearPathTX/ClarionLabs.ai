"""
Job Status API Routes

WebSocket and REST endpoints for real-time job status tracking.
Allows clients to monitor media generation progress in real-time.
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException, Query, Depends
from loguru import logger
import json
import asyncio
from typing import Set
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.services.job_status_service import JobStatusService, JobStatus
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/jobs", tags=["Job Status"])

# Track active WebSocket connections per job
# worker-safe: media generation WebSockets are cross-worker-safe via sticky
# sessions + low-volume nature of media jobs. Revisit if job broadcasts are
# ever triggered from background workers (Celery) rather than web requests.
active_connections: dict[str, Set[WebSocket]] = {}


class ConnectionManager:
    """Manages WebSocket connections for job status updates"""

    def __init__(self):
        self.active_connections: dict[str, Set[WebSocket]] = {}

    async def connect(self, job_id: str, websocket: WebSocket):
        """Register a new WebSocket connection for a job"""
        await websocket.accept()
        if job_id not in self.active_connections:
            self.active_connections[job_id] = set()
        self.active_connections[job_id].add(websocket)
        logger.info(f"Client connected to job {job_id}. Active connections: {len(self.active_connections[job_id])}")

    def disconnect(self, job_id: str, websocket: WebSocket):
        """Remove a WebSocket connection"""
        if job_id in self.active_connections:
            self.active_connections[job_id].discard(websocket)
            if not self.active_connections[job_id]:
                del self.active_connections[job_id]
            logger.info(f"Client disconnected from job {job_id}")

    async def broadcast(self, job_id: str, message: dict):
        """Broadcast status update to all clients watching a job"""
        if job_id not in self.active_connections:
            return

        disconnected = set()
        for connection in self.active_connections[job_id]:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error sending WebSocket message: {e}")
                disconnected.add(connection)

        # Clean up disconnected clients
        for connection in disconnected:
            self.disconnect(job_id, connection)

    async def send_personal(self, websocket: WebSocket, message: dict):
        """Send message to a specific client"""
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.error(f"Error sending personal WebSocket message: {e}")


manager = ConnectionManager()


@router.websocket("/ws/{job_id}")
async def websocket_endpoint(websocket: WebSocket, job_id: str):
    """
    WebSocket endpoint for real-time job status updates.

    Usage (JavaScript):
    ```javascript
    const ws = new WebSocket(`ws://localhost:8000/jobs/ws/${jobId}`);
    ws.onmessage = (event) => {
      const status = JSON.parse(event.data);
      console.log(`Status: ${status.status}, Progress: ${status.progress_percent}%`);
    };
    ```
    """
    await manager.connect(job_id, websocket)

    try:
        # Send initial status immediately
        initial_status = JobStatusService.get_status(job_id)
        if initial_status:
            await manager.send_personal(websocket, {
                "type": "status_update",
                "data": initial_status,
            })
        else:
            await manager.send_personal(websocket, {
                "type": "error",
                "message": f"Job {job_id} not found",
            })

        # Keep connection open and listen for ping/pong
        while True:
            # Wait for client message (acts as heartbeat)
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=60)
                if data == "ping":
                    await manager.send_personal(websocket, {"type": "pong"})
            except asyncio.TimeoutError:
                # Connection timeout - client likely disconnected
                break
            except Exception as e:
                logger.debug(f"WebSocket receive error: {e}")
                break

    except WebSocketDisconnect:
        manager.disconnect(job_id, websocket)
        logger.info(f"WebSocket disconnected for job {job_id}")


@router.get("/status/{job_id}")
async def get_job_status(
    job_id: str,
    current_user: User = Depends(get_current_user),
):
    """
    Get current status of a job via REST API.

    Args:
        job_id: Job identifier

    Returns:
        Job status object with progress, current step, error (if any)
    """
    status = JobStatusService.get_status(job_id)

    if not status:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    return {
        "type": "status_update",
        "data": status,
    }


@router.post("/cancel/{job_id}")
async def cancel_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
):
    """
    Cancel a job.

    Args:
        job_id: Job identifier

    Returns:
        Updated job status
    """
    status = JobStatusService.get_status(job_id)

    if not status:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    if status["status"] in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel job in {status['status']} state",
        )

    # Cancel the job
    cancelled_status = JobStatusService.cancel_job(job_id)

    # Broadcast cancellation to all watching clients
    await manager.broadcast(job_id, {
        "type": "status_update",
        "data": cancelled_status,
    })

    return {
        "type": "status_update",
        "data": cancelled_status,
    }


@router.get("/active")
async def get_active_jobs(
    current_user: User = Depends(get_current_user),
):
    """
    Get all currently active jobs.

    Returns:
        List of active job IDs
    """
    return {
        "active_jobs": JobStatusService.get_active_jobs(),
    }


@router.get("/user-jobs")
async def get_user_jobs(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
):
    """
    Get recent jobs for the current user.

    Args:
        limit: Maximum number of jobs to return

    Returns:
        List of recent job statuses
    """
    # Filter by authenticated user
    jobs = JobStatusService.get_user_jobs(user_id=str(current_user.id), limit=limit)

    return {
        "jobs": jobs,
        "total": len(jobs),
    }


async def broadcast_job_status(job_id: str, status_data: dict):
    """
    Helper function to broadcast job status to all connected clients.
    Called from media generation routes when status updates.

    Args:
        job_id: Job identifier
        status_data: Status data from JobStatusService
    """
    await manager.broadcast(job_id, {
        "type": "status_update",
        "data": status_data,
    })
