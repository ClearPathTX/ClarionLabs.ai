"""
Job Status Tracking Service

Manages real-time status updates for media generation jobs using Redis.
Provides WebSocket-friendly status updates and job lifecycle management.
"""

import json
import os
from datetime import datetime
from typing import Optional, Dict, Any
from loguru import logger
import redis

# Redis connection - try with env URL first, fallback to local without password
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

def get_redis_client():
    """Get Redis client with fallback for local development"""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()  # Test connection
        return client
    except redis.exceptions.AuthenticationError:
        # Local Redis without password
        logger.warning("Redis auth failed, trying localhost without password")
        return redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    except redis.exceptions.ConnectionError:
        logger.warning("Redis connection failed, job tracking will be disabled")
        return None

redis_client = get_redis_client()

# Key prefixes for Redis storage
JOB_STATUS_PREFIX = "job_status:"
JOB_PROGRESS_PREFIX = "job_progress:"
JOB_ACTIVE_PREFIX = "job_active:"
JOB_QUEUE_PREFIX = "job_queue"


class JobStatus:
    """Job status constants"""
    PENDING = "pending"
    QUEUED = "queued"
    OPTIMIZING_PROMPT = "optimizing_prompt"
    GENERATING = "generating"
    DOWNLOADING = "downloading"
    COMPOSITING = "compositing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobStatusService:
    """Service for tracking job status in Redis"""

    @staticmethod
    def create_job(job_id: str, media_type: str, prompt: str) -> Dict[str, Any]:
        """
        Create a new job entry in Redis.

        Args:
            job_id: Unique job identifier
            media_type: 'image' or 'video'
            prompt: User's prompt/request

        Returns:
            Job status dict
        """
        job_data = {
            "id": job_id,
            "media_type": media_type,
            "prompt": prompt,
            "status": JobStatus.PENDING,
            "created_at": datetime.utcnow().isoformat(),
            "started_at": None,
            "completed_at": None,
            "progress_percent": 0,
            "current_step": "Initializing...",
            "estimated_duration_seconds": 60 if media_type == "video" else 30,
            "elapsed_seconds": 0,
            "error": None,
            "media_url": None,
            "file_size_bytes": None,
        }

        # Store job data as JSON (skip if Redis unavailable)
        if redis_client:
            try:
                redis_client.setex(
                    f"{JOB_STATUS_PREFIX}{job_id}",
                    86400,  # 24-hour expiration
                    json.dumps(job_data),
                )
                # Add to active jobs set
                redis_client.sadd(JOB_ACTIVE_PREFIX, job_id)
            except Exception as e:
                logger.warning(f"Redis error creating job {job_id}: {e}")

        logger.info(f"Created job {job_id} for {media_type} generation")
        return job_data

    @staticmethod
    def update_status(
        job_id: str,
        status: str,
        current_step: Optional[str] = None,
        progress_percent: Optional[int] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Update job status in Redis.

        Args:
            job_id: Job identifier
            status: New status (from JobStatus constants)
            current_step: Description of current step
            progress_percent: Progress percentage (0-100)
            error: Error message if failed

        Returns:
            Updated job status dict
        """
        if not redis_client:
            logger.info(f"Job {job_id} updated: {status} - {current_step or ''} (Redis unavailable)")
            return {"id": job_id, "status": status, "current_step": current_step}

        key = f"{JOB_STATUS_PREFIX}{job_id}"

        try:
            job_data = json.loads(redis_client.get(key) or "{}")
        except (json.JSONDecodeError, TypeError, Exception) as e:
            logger.error(f"Could not load job data for {job_id}: {e}")
            return {}

        # Update fields
        job_data["status"] = status

        if current_step:
            job_data["current_step"] = current_step

        if progress_percent is not None:
            job_data["progress_percent"] = min(100, max(0, progress_percent))

        if status == JobStatus.GENERATING and not job_data.get("started_at"):
            job_data["started_at"] = datetime.utcnow().isoformat()

        if status in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
            job_data["completed_at"] = datetime.utcnow().isoformat()
            job_data["progress_percent"] = 100 if status == JobStatus.COMPLETED else job_data["progress_percent"]

        if error:
            job_data["error"] = error

        # Update in Redis
        try:
            redis_client.setex(
                key,
                86400,  # 24-hour expiration
                json.dumps(job_data),
            )
        except Exception as e:
            logger.warning(f"Redis error updating job {job_id}: {e}")

        logger.info(f"Job {job_id} updated: {status} - {current_step or ''}")
        return job_data

    @staticmethod
    def get_status(job_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve job status from Redis.

        Args:
            job_id: Job identifier

        Returns:
            Job status dict or None if not found
        """
        if not redis_client:
            return None
        try:
            data = redis_client.get(f"{JOB_STATUS_PREFIX}{job_id}")
            if data:
                return json.loads(data)
        except (json.JSONDecodeError, TypeError, Exception) as e:
            logger.error(f"Could not load job data for {job_id}: {e}")
        return None

    @staticmethod
    def complete_job(
        job_id: str,
        media_url: str,
        file_size_bytes: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Mark job as completed with media URL.

        Args:
            job_id: Job identifier
            media_url: URL/path to generated media
            file_size_bytes: Size of generated file

        Returns:
            Updated job status dict
        """
        job_data = {
            "id": job_id,
            "status": JobStatus.COMPLETED,
            "media_url": media_url,
            "file_size_bytes": file_size_bytes,
            "completed_at": datetime.utcnow().isoformat(),
            "progress_percent": 100,
            "current_step": "Complete",
            "error": None,
        }

        if not redis_client:
            logger.info(f"Job {job_id} completed successfully (Redis unavailable)")
            return job_data

        key = f"{JOB_STATUS_PREFIX}{job_id}"

        try:
            existing_data = json.loads(redis_client.get(key) or "{}")
            existing_data.update(job_data)
            job_data = existing_data
        except (json.JSONDecodeError, TypeError, Exception) as e:
            logger.warning(f"Could not load existing job data for {job_id}: {e}")

        try:
            redis_client.setex(
                key,
                86400,  # Keep for 24 hours for user reference
                json.dumps(job_data),
            )
        except Exception as e:
            logger.warning(f"Redis error completing job {job_id}: {e}")

        logger.info(f"Job {job_id} completed successfully")
        return job_data

    @staticmethod
    def fail_job(job_id: str, error_message: str) -> Dict[str, Any]:
        """
        Mark job as failed with error message.

        Args:
            job_id: Job identifier
            error_message: Description of failure

        Returns:
            Updated job status dict
        """
        job_data = {
            "id": job_id,
            "status": JobStatus.FAILED,
            "error": error_message,
            "completed_at": datetime.utcnow().isoformat(),
            "current_step": f"Failed: {error_message[:100]}",
        }

        if not redis_client:
            logger.error(f"Job {job_id} failed: {error_message} (Redis unavailable)")
            return job_data

        key = f"{JOB_STATUS_PREFIX}{job_id}"

        try:
            existing_data = json.loads(redis_client.get(key) or "{}")
            existing_data.update(job_data)
            job_data = existing_data
        except (json.JSONDecodeError, TypeError, Exception) as e:
            logger.warning(f"Could not load existing job data for {job_id}: {e}")

        try:
            redis_client.setex(
                key,
                86400,  # Keep for 24 hours for debugging
                json.dumps(job_data),
            )
        except Exception as e:
            logger.warning(f"Redis error failing job {job_id}: {e}")

        logger.error(f"Job {job_id} failed: {error_message}")
        return job_data

    @staticmethod
    def cancel_job(job_id: str) -> Dict[str, Any]:
        """
        Cancel a job.

        Args:
            job_id: Job identifier

        Returns:
            Updated job status dict
        """
        return JobStatusService.update_status(
            job_id,
            JobStatus.CANCELLED,
            current_step="Cancelled by user",
        )

    @staticmethod
    def get_active_jobs() -> list[str]:
        """
        Get all currently active job IDs.

        Returns:
            List of active job IDs
        """
        if not redis_client:
            return []
        try:
            return list(redis_client.smembers(JOB_ACTIVE_PREFIX))
        except Exception as e:
            logger.warning(f"Redis error getting active jobs: {e}")
            return []

    @staticmethod
    def get_user_jobs(user_id: str, limit: int = 20) -> list[Dict[str, Any]]:
        """
        Get recent jobs for a user (from metadata, requires user_id in job creation).

        Args:
            user_id: User identifier
            limit: Maximum number of jobs to return

        Returns:
            List of job status dicts
        """
        # This requires storing user_id in job creation
        # For now, returns all active jobs (can be enhanced later)
        jobs = []
        for job_id in JobStatusService.get_active_jobs()[-limit:]:
            job = JobStatusService.get_status(job_id)
            if job:
                jobs.append(job)
        return jobs

    @staticmethod
    def cleanup_old_jobs(hours: int = 24) -> int:
        """
        Clean up jobs older than specified hours (manual cleanup).
        Redis auto-expires with setex, but this can force cleanup.

        Args:
            hours: Age threshold in hours

        Returns:
            Number of jobs cleaned up
        """
        # Redis TTL handles this automatically with setex
        # This is here for manual triggers if needed
        logger.info(f"Old job cleanup completed (handled by Redis TTL)")
        return 0


# Helper functions for easy access
def create_job(job_id: str, media_type: str, prompt: str) -> Dict[str, Any]:
    """Convenience function"""
    return JobStatusService.create_job(job_id, media_type, prompt)


def update_status(
    job_id: str,
    status: str,
    current_step: Optional[str] = None,
    progress_percent: Optional[int] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Convenience function"""
    return JobStatusService.update_status(job_id, status, current_step, progress_percent, error)


def get_status(job_id: str) -> Optional[Dict[str, Any]]:
    """Convenience function"""
    return JobStatusService.get_status(job_id)


def complete_job(job_id: str, media_url: str, file_size_bytes: Optional[int] = None) -> Dict[str, Any]:
    """Convenience function"""
    return JobStatusService.complete_job(job_id, media_url, file_size_bytes)


def fail_job(job_id: str, error_message: str) -> Dict[str, Any]:
    """Convenience function"""
    return JobStatusService.fail_job(job_id, error_message)
