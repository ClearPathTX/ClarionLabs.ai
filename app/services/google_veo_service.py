"""
Google Veo 3 Video Generation Service

Uses Google Cloud's Vertex AI Veo 3 API for AI-powered video generation.
Veo 3 is Google's best model - generates video AND audio together with lip-syncing.

Pricing: ~$0.35/second of video generated
Replaces Runway ML for video generation in the Media Generator.
"""

import os
import json
import asyncio
import httpx
from typing import Optional, Dict, Any
from datetime import datetime

from google.oauth2 import service_account
from google.auth.transport.requests import Request
from loguru import logger

from app.services.job_status_service import JobStatusService, JobStatus


class GoogleVeoService:
    """Service for generating videos using Google's Veo API via Vertex AI."""

    def __init__(self):
        self.credentials = None
        self.project_id = os.getenv("GOOGLE_VEO_PROJECT_ID", "ai-commercial-project")
        self.location = "us-central1"  # Veo is available in us-central1
        self._initialize_credentials()

    def _initialize_credentials(self):
        """Initialize Google Cloud credentials from service account JSON."""
        credentials_path = os.getenv("GOOGLE_VEO_CREDENTIALS")

        if not credentials_path:
            logger.warning("GOOGLE_VEO_CREDENTIALS not set - Veo will not work")
            return

        try:
            # Load service account credentials
            self.credentials = service_account.Credentials.from_service_account_file(
                credentials_path,
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            logger.info(f"Google Veo credentials loaded for project: {self.project_id}")
        except Exception as e:
            logger.error(f"Failed to load Google Veo credentials: {e}")
            self.credentials = None

    def _get_access_token(self) -> str:
        """Get a valid access token, refreshing if necessary."""
        if not self.credentials:
            raise Exception("Google Veo credentials not initialized")

        # Refresh token if expired
        if not self.credentials.valid:
            self.credentials.refresh(Request())

        return self.credentials.token

    async def generate_video(
        self,
        prompt: str,
        duration_seconds: int = 5,
        aspect_ratio: str = "16:9",
        job_id: Optional[str] = None,
        max_retries: int = 2,
        include_audio: bool = False,  # Disable audio by default to avoid random speech
    ) -> Dict[str, Any]:
        """
        Generate a video using Google Veo API.

        Args:
            prompt: Video generation prompt
            duration_seconds: Duration of the video (5-8 seconds supported)
            aspect_ratio: Aspect ratio ("16:9", "9:16", "1:1")
            job_id: Optional job ID for status tracking
            max_retries: Maximum retry attempts

        Returns:
            Dict with video URL and status
        """
        if not self.credentials:
            raise Exception("Google Veo credentials not configured")

        logger.info(f"Generating video with Google Veo 3: {prompt[:100]}...")

        # Update status: Starting generation
        if job_id:
            JobStatusService.update_status(
                job_id,
                JobStatus.GENERATING,
                current_step="Generating video with Google Veo 3...",
                progress_percent=10,
            )

        # Veo 3 supports 4, 6, or 8 seconds only
        # Map requested duration to nearest valid value
        if duration_seconds <= 5:
            duration = 4
        elif duration_seconds <= 7:
            duration = 6
        else:
            duration = 8
        logger.info(f"Requested duration: {duration_seconds}s, using Veo duration: {duration}s")

        # Truncate prompt to 1000 chars (Veo limit)
        prompt_text = prompt[:1000] if len(prompt) > 1000 else prompt

        # Build the API endpoint for Veo 3 (Google's best model - video + audio with lip-sync)
        model_id = "veo-3.0-generate-001"
        api_url = f"https://{self.location}-aiplatform.googleapis.com/v1/projects/{self.project_id}/locations/{self.location}/publishers/google/models/{model_id}:predictLongRunning"

        logger.info(f"Veo API URL: {api_url}")

        headers = {
            "Authorization": f"Bearer {self._get_access_token()}",
            "Content-Type": "application/json",
        }

        # Request payload for Veo 3
        payload = {
            "instances": [
                {
                    "prompt": prompt_text,
                }
            ],
            "parameters": {
                "sampleCount": 1,
                "aspectRatio": aspect_ratio,
                "durationSeconds": duration,
                "personGeneration": "allow_adult",
                "generateAudio": include_audio,  # Disable to prevent random speech/sounds
            }
        }

        logger.info(f"Veo 3 request - Audio enabled: {include_audio}")

        last_error = None
        for attempt in range(max_retries + 1):
            try:
                if attempt > 0:
                    logger.info(f"Retry attempt {attempt}/{max_retries} for Google Veo...")
                    if job_id:
                        JobStatusService.update_status(
                            job_id,
                            JobStatus.GENERATING,
                            current_step=f"Retrying video generation (attempt {attempt + 1})...",
                            progress_percent=5,
                        )
                    await asyncio.sleep(2 * attempt)  # Exponential backoff

                async with httpx.AsyncClient(timeout=600.0) as client:
                    logger.info(f"Calling Google Veo API: {api_url}")
                    logger.debug(f"Request payload: {json.dumps(payload, indent=2)}")

                    # Make the initial request
                    response = await client.post(
                        api_url,
                        headers=headers,
                        json=payload
                    )

                    logger.info(f"Veo response status: {response.status_code}")

                    if response.status_code not in [200, 201]:
                        error_text = response.text
                        logger.error(f"Veo API error: {response.status_code} - {error_text}")

                        # Check if retryable
                        if response.status_code in [429, 500, 502, 503, 504] and attempt < max_retries:
                            last_error = f"Veo API error (status {response.status_code})"
                            continue
                        raise Exception(f"Veo API error: {error_text}")

                    result = response.json()
                    logger.info(f"Veo response: {json.dumps(result, indent=2)[:500]}")

                    # Check if this is an async operation that needs polling
                    if "name" in result:
                        # Long-running operation - poll for completion
                        operation_name = result["name"]
                        return await self._poll_operation(
                            client, operation_name, headers, job_id
                        )

                    # Synchronous response - extract video URL
                    predictions = result.get("predictions", [])
                    if predictions:
                        video_data = predictions[0]

                        # Video might be base64 encoded or a URL
                        if "bytesBase64Encoded" in video_data:
                            # Save base64 video to temp file and return path
                            video_url = await self._save_base64_video(
                                video_data["bytesBase64Encoded"]
                            )
                        elif "gcsUri" in video_data:
                            video_url = video_data["gcsUri"]
                        else:
                            video_url = video_data.get("uri") or video_data.get("url")

                        if video_url:
                            if job_id:
                                JobStatusService.update_status(
                                    job_id,
                                    JobStatus.DOWNLOADING,
                                    current_step="Downloading video file...",
                                    progress_percent=90,
                                )
                            return {
                                "url": video_url,
                                "status": "complete",
                                "message": "Video generated with Google Veo 3"
                            }

                    raise Exception("No video URL found in Veo response")

            except httpx.TimeoutException as e:
                last_error = f"Request timeout: {str(e)}"
                logger.warning(f"Veo timeout on attempt {attempt + 1}: {last_error}")
                if attempt < max_retries:
                    continue
                raise Exception(f"Veo request timed out after {max_retries + 1} attempts")

            except httpx.ConnectError as e:
                last_error = f"Connection error: {str(e)}"
                logger.warning(f"Veo connection error on attempt {attempt + 1}: {last_error}")
                if attempt < max_retries:
                    continue
                raise Exception(f"Could not connect to Veo API after {max_retries + 1} attempts")

            except Exception as e:
                last_error = str(e)
                logger.error(f"Veo generation failed: {last_error}")
                raise

        raise Exception(f"Veo generation failed after {max_retries + 1} attempts: {last_error}")

    async def _poll_operation(
        self,
        client: httpx.AsyncClient,
        operation_name: str,
        headers: Dict[str, str],
        job_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Poll a long-running operation until completion."""

        # fetchPredictOperation endpoint is on the MODEL, not the operation
        # operation_name format: projects/.../models/MODEL_ID/operations/OPERATION_ID
        # Extract model path from operation name (everything before /operations/)
        model_path = operation_name.rsplit("/operations/", 1)[0]
        operation_url = f"https://{self.location}-aiplatform.googleapis.com/v1/{model_path}:fetchPredictOperation"

        max_polls = 120  # 10 minutes with 5 second intervals
        poll_count = 0

        logger.info(f"Polling Veo operation: {operation_url}")
        logger.info(f"Operation name: {operation_name}")

        while poll_count < max_polls:
            await asyncio.sleep(5)

            # Refresh token if needed
            headers["Authorization"] = f"Bearer {self._get_access_token()}"

            # POST to fetchPredictOperation with operationName in body
            response = await client.post(
                operation_url,
                headers=headers,
                json={"operationName": operation_name}
            )

            if response.status_code == 200:
                result = response.json()

                done = result.get("done", False)
                logger.info(f"Veo 3 operation status: done={done}")

                # Update job status with progress
                if job_id:
                    elapsed = poll_count * 5
                    progress = min(90, 10 + (elapsed / 600 * 80))
                    JobStatusService.update_status(
                        job_id,
                        JobStatus.GENERATING,
                        current_step=f"Generating video... ({elapsed}s elapsed)",
                        progress_percent=int(progress),
                    )

                if done:
                    # Check for error
                    if "error" in result:
                        error = result["error"]
                        raise Exception(f"Veo operation failed: {error.get('message', error)}")

                    logger.info(f"Veo operation completed. Response: {json.dumps(result)[:1000]}")

                    # Extract video from response - Veo uses "videos" array
                    response_data = result.get("response", {})
                    videos = response_data.get("videos", [])
                    predictions = response_data.get("predictions", [])

                    video_url = None

                    # Try videos array first (Veo format)
                    if videos:
                        video_data = videos[0]
                        if "bytesBase64Encoded" in video_data:
                            video_url = await self._save_base64_video(
                                video_data["bytesBase64Encoded"]
                            )
                            logger.info(f"Saved base64 video from videos array: {video_url}")
                        else:
                            video_url = video_data.get("gcsUri") or video_data.get("uri")
                            logger.info(f"Found video URL in videos array: {video_url}")

                    # Fall back to predictions array
                    elif predictions:
                        video_data = predictions[0]

                        if "bytesBase64Encoded" in video_data:
                            video_url = await self._save_base64_video(
                                video_data["bytesBase64Encoded"]
                            )
                        elif "gcsUri" in video_data:
                            video_url = video_data["gcsUri"]
                        else:
                            video_url = video_data.get("uri") or video_data.get("url")

                    # Try metadata
                    if not video_url:
                        metadata = result.get("metadata", {})
                        video_url = metadata.get("outputGcsUri")

                    # Try generatedVideos (Veo 3 format)
                    # Structure: response.generatedVideos[0].video.bytesBase64Encoded
                    if not video_url:
                        generated_videos = response_data.get("generatedVideos", [])
                        if generated_videos:
                            video_data = generated_videos[0]
                            logger.info(f"Processing generatedVideos[0]: keys={video_data.keys() if isinstance(video_data, dict) else type(video_data)}")

                            # Veo 3 format: video is an object with bytesBase64Encoded or uri
                            if "video" in video_data:
                                video_obj = video_data["video"]
                                logger.info(f"Video object: keys={video_obj.keys() if isinstance(video_obj, dict) else type(video_obj)}")

                                if isinstance(video_obj, dict):
                                    if "bytesBase64Encoded" in video_obj:
                                        video_url = await self._save_base64_video(video_obj["bytesBase64Encoded"])
                                        logger.info(f"Saved video from generatedVideos.video.bytesBase64Encoded: {video_url}")
                                    elif "uri" in video_obj:
                                        video_url = video_obj["uri"]
                                        logger.info(f"Found video URI in generatedVideos.video.uri: {video_url}")
                                    elif "gcsUri" in video_obj:
                                        video_url = video_obj["gcsUri"]
                                        logger.info(f"Found video GCS URI: {video_url}")
                                elif isinstance(video_obj, str):
                                    # If video is directly a base64 string
                                    video_url = await self._save_base64_video(video_obj)
                                    logger.info(f"Saved video from generatedVideos.video (string): {video_url}")

                            # Alternative: bytesBase64Encoded directly on video_data
                            elif "bytesBase64Encoded" in video_data:
                                video_url = await self._save_base64_video(video_data["bytesBase64Encoded"])
                                logger.info(f"Saved base64 video from generatedVideos[0].bytesBase64Encoded: {video_url}")

                    # Log full response if we still can't find video
                    if not video_url:
                        logger.error(f"Could not find video URL. Full response: {json.dumps(result)}")
                        logger.error(f"Response data keys: {response_data.keys() if response_data else 'None'}")

                    if video_url:
                        if job_id:
                            JobStatusService.update_status(
                                job_id,
                                JobStatus.DOWNLOADING,
                                current_step="Downloading video file...",
                                progress_percent=90,
                            )
                        return {
                            "url": video_url,
                            "status": "complete",
                            "message": "Video generated with Google Veo 3"
                        }

                    raise Exception("Veo completed but no video URL found in response")

            else:
                # Log non-200 responses
                logger.warning(f"Veo poll returned status {response.status_code}: {response.text[:500]}")
                if response.status_code == 404:
                    raise Exception(f"Veo operation not found - may have expired or invalid operation ID")

            poll_count += 1

        raise Exception("Veo video generation timed out after 10 minutes")

    async def _save_base64_video(self, base64_data: str) -> str:
        """Save base64-encoded video to a temporary file and return the path."""
        import base64
        import tempfile
        import uuid

        # Decode base64
        video_bytes = base64.b64decode(base64_data)

        # Save to temp file
        temp_dir = tempfile.gettempdir()
        filename = f"veo_video_{uuid.uuid4().hex[:8]}.mp4"
        filepath = os.path.join(temp_dir, filename)

        with open(filepath, "wb") as f:
            f.write(video_bytes)

        logger.info(f"Saved Veo video to: {filepath} ({len(video_bytes)} bytes)")
        return filepath

    def is_available(self) -> bool:
        """Check if Veo service is available."""
        return self.credentials is not None


# Singleton instance
google_veo_service = GoogleVeoService()
