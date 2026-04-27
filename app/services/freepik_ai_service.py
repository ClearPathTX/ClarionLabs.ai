"""
Freepik AI Service — Unified client for Freepik's AI generation + editing APIs.

Capabilities:
  IMAGE GENERATION  — Mystic (photorealistic), Flux 2 Pro (professional), Flux 2 Turbo (fast), HyperFlux (instant)
  VIDEO GENERATION  — WAN 2.5 T2V (text-to-video 1080p), Kling O1 Pro (image-to-video)
  IMAGE EDITING     — Upscale (2x/4x/8x/16x), Relight, Style Transfer
  AUDIO             — Music generation, Sound effects

All endpoints are async (submit → poll task_id → COMPLETED).
Auth via x-freepik-api-key header.
"""

import asyncio
import os
from typing import Optional, Dict, Any, List, Literal
from loguru import logger
import httpx

from app.core.config import settings
from app.services.job_status_service import JobStatusService, JobStatus


# ---------------------------------------------------------------------------
# Model registry — single source of truth for the UI model picker
# ---------------------------------------------------------------------------
FREEPIK_IMAGE_MODELS: Dict[str, Dict[str, Any]] = {
    "mystic": {
        "endpoint": "/v1/ai/mystic",
        "label": "Mystic",
        "description": "Freepik's proprietary model — ultra-realistic images",
        "speed": "medium",
        "quality": "highest",
    },
    "flux-2-pro": {
        "endpoint": "/v1/ai/text-to-image/flux-2-pro",
        "label": "Flux 2 Pro",
        "description": "Professional quality with image-to-image support",
        "speed": "medium",
        "quality": "high",
    },
    "flux-2-turbo": {
        "endpoint": "/v1/ai/text-to-image/flux-2-turbo",
        "label": "Flux 2 Turbo",
        "description": "Cost-optimized speed variant — great for iteration",
        "speed": "fast",
        "quality": "good",
    },
    "hyperflux": {
        "endpoint": "/v1/ai/hyperflux",
        "label": "HyperFlux",
        "description": "Near-instant generation for rapid prototyping",
        "speed": "instant",
        "quality": "good",
    },
}

FREEPIK_VIDEO_MODELS: Dict[str, Dict[str, Any]] = {
    "wan-t2v": {
        "endpoint": "/v1/ai/text-to-video/wan-2-5-t2v-1080p",
        "label": "WAN 2.5 (Text→Video)",
        "description": "Text-to-video at 1080p — no source image needed",
        "speed": "slow",
        "quality": "high",
    },
    "wan-i2v": {
        "endpoint": "/v1/ai/image-to-video/wan-2-5-i2v-1080p",
        "label": "WAN 2.5 (Image→Video)",
        "description": "Animate a generated image into a 1080p video",
        "speed": "slow",
        "quality": "high",
    },
}

FREEPIK_EDIT_TOOLS: Dict[str, Dict[str, Any]] = {
    "upscale": {
        "endpoint": "/v1/ai/image-upscaler",
        "label": "AI Upscale",
        "description": "Enhance resolution 2x–16x with AI detail recovery",
    },
    "relight": {
        "endpoint": "/v1/ai/image-relight",
        "label": "AI Relight",
        "description": "Change lighting conditions with a text prompt",
    },
    "style-transfer": {
        "endpoint": "/v1/ai/image-style-transfer",
        "label": "Style Transfer",
        "description": "Apply the visual style of one image onto another",
    },
}

FREEPIK_AUDIO_TOOLS: Dict[str, Dict[str, Any]] = {
    "music": {
        "endpoint": "/v1/ai/music-generation",
        "label": "AI Music",
        "description": "Generate background music from a text description",
    },
    "sound-effects": {
        "endpoint": "/v1/ai/sound-effects",
        "label": "Sound Effects",
        "description": "Generate sound effects from a text description",
    },
}


class FreepikAIService:
    """Async client for all Freepik AI endpoints."""

    BASE_URL = "https://api.freepik.com"
    POLL_INTERVAL = 3  # seconds between status checks
    MAX_POLL_TIME = 600  # 10 minutes max wait

    def __init__(self):
        self.api_key = settings.FREEPIK_API_KEY
        if not self.api_key:
            logger.warning("FREEPIK_API_KEY not configured — Freepik AI features disabled")

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict:
        return {
            "x-freepik-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    # ------------------------------------------------------------------
    # Core: submit task → poll → return result
    # ------------------------------------------------------------------

    async def _submit_task(self, endpoint: str, payload: dict) -> str:
        """POST to a Freepik endpoint and return the task_id."""
        url = f"{self.BASE_URL}{endpoint}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=self._headers(), json=payload)
            if resp.status_code not in (200, 201):
                body = resp.text[:500]
                logger.error(f"Freepik submit failed [{resp.status_code}]: {body}")
                raise Exception(f"Freepik API error ({resp.status_code}): {body}")
            data = resp.json().get("data", {})
            task_id = data.get("task_id")
            if not task_id:
                raise Exception(f"No task_id in Freepik response: {resp.text[:300]}")
            logger.info(f"Freepik task created: {task_id} on {endpoint}")
            return task_id

    async def _poll_task(
        self,
        endpoint: str,
        task_id: str,
        job_id: Optional[str] = None,
        step_label: str = "Processing",
    ) -> List[str]:
        """Poll a Freepik task until COMPLETED. Returns list of result URLs."""
        url = f"{self.BASE_URL}{endpoint}/{task_id}"
        elapsed = 0
        consecutive_errors = 0

        async with httpx.AsyncClient(timeout=30.0) as client:
            while elapsed < self.MAX_POLL_TIME:
                try:
                    resp = await client.get(url, headers=self._headers())
                except httpx.RequestError as e:
                    logger.warning(f"Freepik poll network error: {e}")
                    consecutive_errors += 1
                    if consecutive_errors >= 5:
                        raise Exception(f"Freepik polling failed after {consecutive_errors} consecutive network errors")
                    await asyncio.sleep(self.POLL_INTERVAL)
                    elapsed += self.POLL_INTERVAL
                    continue

                if resp.status_code != 200:
                    # 4xx = client error, fail fast (won't resolve on retry)
                    if 400 <= resp.status_code < 500:
                        raise Exception(f"Freepik API error ({resp.status_code}): {resp.text[:300]}")
                    # 5xx = server error, retry a few times
                    logger.warning(f"Freepik poll {resp.status_code}: {resp.text[:200]}")
                    consecutive_errors += 1
                    if consecutive_errors >= 5:
                        raise Exception(f"Freepik polling failed: {consecutive_errors} consecutive {resp.status_code} errors")
                    await asyncio.sleep(self.POLL_INTERVAL)
                    elapsed += self.POLL_INTERVAL
                    continue

                consecutive_errors = 0  # Reset on success

                data = resp.json().get("data", {})
                status = data.get("status", "").upper()

                if not status:
                    logger.warning(f"Freepik poll: missing status field in response: {resp.text[:200]}")
                    await asyncio.sleep(self.POLL_INTERVAL)
                    elapsed += self.POLL_INTERVAL
                    continue

                # Progress feedback
                if job_id:
                    progress = min(85, 15 + int((elapsed / self.MAX_POLL_TIME) * 70))
                    JobStatusService.update_status(
                        job_id,
                        JobStatus.GENERATING,
                        current_step=f"{step_label}... ({elapsed}s)",
                        progress_percent=progress,
                    )

                if status == "COMPLETED":
                    generated = data.get("generated", [])
                    if not generated:
                        raise Exception("Freepik task completed but returned no output URLs")
                    logger.info(f"Freepik task {task_id} completed — {len(generated)} result(s)")
                    return generated

                if status == "FAILED":
                    error = data.get("error", "Unknown error")
                    raise Exception(f"Freepik task failed: {error}")

                await asyncio.sleep(self.POLL_INTERVAL)
                elapsed += self.POLL_INTERVAL

        raise Exception(f"Freepik task {task_id} timed out after {self.MAX_POLL_TIME}s")

    # ------------------------------------------------------------------
    # IMAGE GENERATION
    # ------------------------------------------------------------------

    async def generate_image(
        self,
        prompt: str,
        model: str = "mystic",
        num_images: int = 1,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate image(s) using a Freepik AI model.

        Args:
            prompt: Text prompt
            model: One of mystic, flux-2-pro, flux-2-turbo, hyperflux
            num_images: Number of images (1–4)
            job_id: Optional job ID for real-time status

        Returns:
            {"urls": [...], "model": "...", "status": "complete"}
        """
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        model_info = FREEPIK_IMAGE_MODELS.get(model)
        if not model_info:
            raise Exception(f"Unknown Freepik image model: {model}. Available: {list(FREEPIK_IMAGE_MODELS.keys())}")

        endpoint = model_info["endpoint"]
        payload: Dict[str, Any] = {"prompt": prompt}

        # Mystic accepts num_images; Flux models generate 1
        if model == "mystic":
            payload["num_images"] = min(num_images, 4)

        if job_id:
            JobStatusService.update_status(
                job_id,
                JobStatus.GENERATING,
                current_step=f"Generating with {model_info['label']}...",
                progress_percent=10,
            )

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, f"Generating with {model_info['label']}")

        if job_id:
            JobStatusService.update_status(
                job_id,
                JobStatus.DOWNLOADING,
                current_step="Image ready — downloading...",
                progress_percent=90,
            )

        return {
            "urls": urls,
            "url": urls[0],  # Primary result for backward compat
            "model": model,
            "model_label": model_info["label"],
            "status": "complete",
        }

    # ------------------------------------------------------------------
    # VIDEO GENERATION
    # ------------------------------------------------------------------

    async def generate_video(
        self,
        prompt: str,
        model: str = "wan-t2v",
        source_image_url: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate video using a Freepik AI model.

        Args:
            prompt: Text prompt describing the video
            model: wan-t2v (text-to-video) or wan-i2v (image-to-video)
            source_image_url: Required for wan-i2v — the image to animate
            job_id: Optional job ID for real-time status
        """
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        model_info = FREEPIK_VIDEO_MODELS.get(model)
        if not model_info:
            raise Exception(f"Unknown Freepik video model: {model}. Available: {list(FREEPIK_VIDEO_MODELS.keys())}")

        endpoint = model_info["endpoint"]
        payload: Dict[str, Any] = {"prompt": prompt}

        if model == "wan-i2v":
            if not source_image_url:
                raise Exception("wan-i2v requires source_image_url")
            payload["image"] = source_image_url

        if job_id:
            JobStatusService.update_status(
                job_id,
                JobStatus.GENERATING,
                current_step=f"Generating video with {model_info['label']}...",
                progress_percent=10,
            )

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, f"Generating video with {model_info['label']}")

        if job_id:
            JobStatusService.update_status(
                job_id,
                JobStatus.DOWNLOADING,
                current_step="Video ready — downloading...",
                progress_percent=90,
            )

        return {
            "url": urls[0],
            "model": model,
            "model_label": model_info["label"],
            "status": "complete",
        }

    # ------------------------------------------------------------------
    # IMAGE EDITING
    # ------------------------------------------------------------------

    async def upscale_image(
        self,
        image_url: str,
        scale_factor: Literal["2x", "4x", "8x", "16x"] = "2x",
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Upscale an image using Freepik AI Upscaler."""
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        endpoint = "/v1/ai/image-upscaler"
        payload = {"image": image_url, "scale_factor": scale_factor}

        if job_id:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step=f"Upscaling {scale_factor}...", progress_percent=10)

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, f"Upscaling {scale_factor}")

        return {"url": urls[0], "tool": "upscale", "scale_factor": scale_factor, "status": "complete"}

    async def relight_image(
        self,
        image_url: str,
        prompt: str,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Change the lighting of an image using a text prompt."""
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        endpoint = "/v1/ai/image-relight"
        payload = {"image": image_url, "prompt": prompt}

        if job_id:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Relighting image...", progress_percent=10)

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, "Relighting")

        return {"url": urls[0], "tool": "relight", "status": "complete"}

    async def style_transfer(
        self,
        image_url: str,
        reference_image_url: str,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Apply the visual style of reference_image onto image."""
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        endpoint = "/v1/ai/image-style-transfer"
        payload = {"image": image_url, "reference_image": reference_image_url}

        if job_id:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Applying style transfer...", progress_percent=10)

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, "Style transfer")

        return {"url": urls[0], "tool": "style-transfer", "status": "complete"}

    # ------------------------------------------------------------------
    # AUDIO GENERATION
    # ------------------------------------------------------------------

    async def generate_music(
        self,
        prompt: str,
        duration_seconds: int = 15,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate background music from a text description."""
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        endpoint = "/v1/ai/music-generation"
        payload = {"prompt": prompt, "music_length_seconds": duration_seconds}

        if job_id:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Generating music...", progress_percent=10)

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, "Generating music")

        return {"url": urls[0], "tool": "music", "duration_seconds": duration_seconds, "status": "complete"}

    async def generate_sound_effect(
        self,
        text: str,
        duration_seconds: float = 5.0,
        job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate a sound effect from a text description."""
        if not self.is_available():
            raise Exception("Freepik API key not configured")

        endpoint = "/v1/ai/sound-effects"
        payload = {"text": text, "duration_seconds": duration_seconds}

        if job_id:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Generating sound effect...", progress_percent=10)

        task_id = await self._submit_task(endpoint, payload)
        urls = await self._poll_task(endpoint, task_id, job_id, "Generating sound effect")

        return {"url": urls[0], "tool": "sound-effect", "status": "complete"}

    # ------------------------------------------------------------------
    # Capabilities listing (for frontend model picker)
    # ------------------------------------------------------------------

    def get_capabilities(self) -> Dict[str, Any]:
        """Return all available models/tools for the frontend to render."""
        available = self.is_available()
        return {
            "available": available,
            "image_models": {k: {**v, "available": available} for k, v in FREEPIK_IMAGE_MODELS.items()},
            "video_models": {k: {**v, "available": available} for k, v in FREEPIK_VIDEO_MODELS.items()},
            "edit_tools": {k: {**v, "available": available} for k, v in FREEPIK_EDIT_TOOLS.items()},
            "audio_tools": {k: {**v, "available": available} for k, v in FREEPIK_AUDIO_TOOLS.items()},
        }


# Singleton
freepik_ai_service = FreepikAIService()
