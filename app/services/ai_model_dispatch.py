"""
AI Model Dispatch Service

Routes media generation requests to the appropriate AI provider:
- OpenAI GPT Image 1.5 for images (default)
- Freepik Mystic / Flux 2 Pro / Flux 2 Turbo / HyperFlux for images
- Google Veo for videos (default, via Vertex AI)
- Freepik WAN 2.5 for videos
- Runway ML for videos (legacy)
"""

from typing import Dict, Optional
from loguru import logger
from fastapi import HTTPException, status
import openai
import os
import asyncio
import httpx
from app.services.job_status_service import JobStatusService, JobStatus
from app.services.google_veo_service import google_veo_service
from app.services.freepik_ai_service import freepik_ai_service, FREEPIK_IMAGE_MODELS, FREEPIK_VIDEO_MODELS

openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# GPT Image models support these sizes. Map placement-derived sizes to nearest valid ones.
_GPT_IMAGE_SUPPORTED_SIZES = {
    "1024x1024", "1536x1024", "1024x1536",
    "1024x1792", "1792x1024",  # gpt-image-1 supports these; verify for your model version
}

_GPT_IMAGE_SIZE_FALLBACK = {
    # If a size isn't directly supported, map to nearest equivalent
    "1024x1792": "1024x1536",  # 9:16 → 2:3 (closest tall portrait)
    "1792x1024": "1536x1024",  # 1.91:1 → 3:2 (closest landscape)
}


def _resolve_gpt_image_size(requested_size: str) -> str:
    """Ensure the image size is supported by GPT Image. Fall back to nearest valid size."""
    if requested_size in _GPT_IMAGE_SUPPORTED_SIZES:
        return requested_size
    fallback = _GPT_IMAGE_SIZE_FALLBACK.get(requested_size, "1024x1024")
    logger.info(f"GPT Image: mapped unsupported size {requested_size} → {fallback}")
    return fallback


async def generate_with_runway_ml(
    prompt: str,
    video_length: Optional[int] = None,
    job_id: Optional[str] = None,
    max_retries: int = 2,
) -> Dict:
    """
    Generate video with Runway ML API with retry logic.

    Args:
        prompt: Video generation prompt
        video_length: Duration in seconds
        job_id: Optional job ID for status tracking
        max_retries: Maximum number of retry attempts (default 2)
    """
    logger.info("Calling Runway ML API for video generation...")

    runway_key = os.getenv("RUNWAY_API_KEY")
    if not runway_key:
        raise Exception("RUNWAY_API_KEY not configured")

    if job_id:
        JobStatusService.update_status(
            job_id,
            JobStatus.GENERATING,
            current_step="Generating video with Runway ML...",
            progress_percent=10,
        )

    headers = {
        "Authorization": f"Bearer {runway_key}",
        "Content-Type": "application/json",
        "X-Runway-Version": "2024-11-06",
    }

    duration_seconds = video_length or 5
    if duration_seconds <= 4:
        duration_seconds = 4
    elif duration_seconds <= 6:
        duration_seconds = 6
    else:
        duration_seconds = 8

    prompt_text = prompt[:1000] if len(prompt) > 1000 else prompt

    payload = {
        "model": "veo3.1",
        "promptText": prompt_text,
        "ratio": "1280:720",
        "duration": duration_seconds,
    }

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            if attempt > 0:
                logger.info(f"Retry attempt {attempt}/{max_retries} for Runway ML...")
                if job_id:
                    JobStatusService.update_status(
                        job_id,
                        JobStatus.GENERATING,
                        current_step=f"Retrying video generation (attempt {attempt + 1})...",
                        progress_percent=5,
                    )
                await asyncio.sleep(2 * attempt)

            async with httpx.AsyncClient(timeout=600.0) as client:
                logger.info("Creating Runway ML video task...")
                api_url = "https://api.runwayml.com/v1/text_to_video"
                logger.info(f"Calling Runway API at: {api_url}")
                logger.info(f"Request payload: {payload}")

                create_response = await client.post(
                    api_url,
                    headers=headers,
                    json=payload,
                )

                logger.info(f"Runway response status: {create_response.status_code}")
                logger.info(f"Runway response text: {create_response.text[:500] if create_response.text else 'empty'}")

                if create_response.status_code not in [200, 201]:
                    try:
                        error_data = create_response.json()
                    except Exception:
                        error_data = create_response.text
                    logger.error(f"Runway creation failed: {create_response.status_code} - {error_data}")

                    if create_response.status_code in [429, 500, 502, 503, 504] and attempt < max_retries:
                        last_error = f"Runway API error (status {create_response.status_code}): {error_data}"
                        continue
                    raise Exception(f"Runway API error: {error_data}")

                try:
                    task_data = create_response.json()
                except Exception as parse_err:
                    logger.error(f"Failed to parse Runway response: {parse_err}")
                    logger.error(f"Response text: {create_response.text}")
                    logger.error(f"Response headers: {create_response.headers}")
                    raise Exception(f"Failed to parse Runway response: {parse_err}")
                task_id = task_data.get("id") or task_data.get("task_id")

                if not task_id:
                    logger.error(f"No task ID in Runway response: {task_data}")
                    raise Exception("No task ID returned from Runway")

                logger.info(f"Runway task created: {task_id}")

                max_polls = 120
                poll_count = 0

                while poll_count < max_polls:
                    await asyncio.sleep(5)

                    status_response = await client.get(
                        f"https://api.runwayml.com/v1/tasks/{task_id}",
                        headers=headers,
                    )

                    if status_response.status_code == 200:
                        try:
                            status_data = status_response.json()
                        except Exception as json_err:
                            logger.error(f"Failed to parse status response as JSON: {json_err}, raw text: {status_response.text[:500]}")
                            raise Exception(f"Failed to parse Runway status response: {json_err}")

                        if not isinstance(status_data, dict):
                            logger.error(f"Runway status response is not a dict: {type(status_data)}, value: {status_data}")
                            raise Exception(f"Runway API returned non-dict status response: {status_data}")

                        task_status = status_data.get("status", "").lower()

                        logger.info(f"Runway task status: {task_status}")

                        if job_id:
                            elapsed = poll_count * 5
                            progress = min(90, 10 + (elapsed / 600 * 80))
                            JobStatusService.update_status(
                                job_id,
                                JobStatus.GENERATING,
                                current_step=f"Generating video... ({elapsed}s elapsed)",
                                progress_percent=int(progress),
                            )

                        if task_status == "succeeded":
                            logger.info(f"Runway task succeeded! Response: {status_data}")

                            video_url = None
                            output = status_data.get("output")

                            if isinstance(output, list) and len(output) > 0:
                                first_output = output[0]
                                if isinstance(first_output, dict):
                                    video_url = first_output.get("url")
                                elif isinstance(first_output, str):
                                    video_url = first_output
                            elif isinstance(output, dict):
                                video_url = output.get("url")
                            elif isinstance(output, str):
                                video_url = output

                            if not video_url:
                                video_url = status_data.get("url")

                            if video_url:
                                logger.info(f"Runway video ready: {video_url[:80]}...")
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
                                    "message": "Video generated with Runway ML",
                                }
                            else:
                                logger.error(f"No video URL found in Runway response: {status_data}")
                                raise Exception("Runway succeeded but no video URL found in response")

                        elif task_status == "failed":
                            error = status_data.get("error", "Unknown error")
                            logger.error(f"Runway task failed: {error}")
                            raise Exception(f"Runway generation failed: {error}")

                    poll_count += 1

                logger.error("Runway generation timed out after 10 minutes")
                raise Exception("Runway video generation timed out")

        except httpx.TimeoutException as e:
            last_error = f"Request timeout: {str(e)}"
            logger.warning(f"Runway ML timeout on attempt {attempt + 1}: {last_error}")
            if attempt < max_retries:
                continue
            raise Exception(f"Runway ML request timed out after {max_retries + 1} attempts")

        except httpx.ConnectError as e:
            last_error = f"Connection error: {str(e)}"
            logger.warning(f"Runway ML connection error on attempt {attempt + 1}: {last_error}")
            if attempt < max_retries:
                continue
            raise Exception(f"Could not connect to Runway ML API after {max_retries + 1} attempts")

        except Exception as e:
            last_error = str(e)
            logger.error(f"Runway ML generation failed: {last_error}")
            raise

    raise Exception(f"Runway ML generation failed after {max_retries + 1} attempts: {last_error}")


async def generate_media_with_ai(
    prompt: str,
    media_type: str,
    video_length: Optional[int] = None,
    job_id: Optional[str] = None,
    image_size: str = "1024x1024",
    include_audio: bool = False,
    model: Optional[str] = None,
) -> Dict:
    """
    Generate media using available APIs.

    Supports:
    - GPT Image 1.5 for images (default)
    - Freepik Mystic / Flux 2 Pro / Flux 2 Turbo / HyperFlux for images
    - Google Veo 3 for videos (default, via Vertex AI)
    - Freepik WAN 2.5 for videos (text-to-video / image-to-video)

    Args:
        prompt: Generation prompt
        media_type: 'image' or 'video'
        video_length: Duration for videos (5-8 seconds for Veo)
        job_id: Optional job ID for status tracking
        image_size: Image dimensions (1024x1024, 1536x1024, 1024x1536, 1792x1024, 1024x1792)
        include_audio: Whether to include AI-generated audio
        model: AI model override — None uses defaults (gpt-image / veo)
    """
    try:
        if media_type == "image":
            if model and model in FREEPIK_IMAGE_MODELS:
                logger.info(f"Using Freepik model '{model}' for image generation")
                result = await freepik_ai_service.generate_image(
                    prompt=prompt,
                    model=model,
                    job_id=job_id,
                )
                return {"url": result["url"], "revised_prompt": prompt}

            if job_id:
                JobStatusService.update_status(
                    job_id,
                    JobStatus.GENERATING,
                    current_step="Generating image with GPT Image 1.5...",
                    progress_percent=15,
                )

            resolved_size = _resolve_gpt_image_size(image_size)
            logger.info(f"Generating image with size: {resolved_size} (requested: {image_size})")
            response = openai_client.images.generate(
                model="gpt-image-1.5",
                prompt=prompt,
                size=resolved_size,
                quality="high",
                n=1,
            )

            if job_id:
                JobStatusService.update_status(
                    job_id,
                    JobStatus.DOWNLOADING,
                    current_step="Processing image...",
                    progress_percent=90,
                )

            image_data = response.data[0]
            if image_data.b64_json:
                image_url = f"data:image/png;base64,{image_data.b64_json}"
                logger.info(f"GPT Image 1.5 returned base64 image (length: {len(image_data.b64_json)})")
            elif image_data.url:
                image_url = image_data.url
                logger.info(f"GPT Image 1.5 returned URL: {image_url[:60]}...")
            else:
                raise Exception("No image data returned from GPT Image 1.5")

            return {
                "url": image_url,
                "revised_prompt": image_data.revised_prompt,
            }
        else:
            if model and model in FREEPIK_VIDEO_MODELS:
                logger.info(f"Using Freepik model '{model}' for video generation")
                result = await freepik_ai_service.generate_video(
                    prompt=prompt,
                    model=model,
                    job_id=job_id,
                )
                return {"url": result["url"], "status": "complete"}

            logger.info(f"Video generation requested: {prompt[:100]}...")

            if not google_veo_service.is_available():
                raise Exception("Google Veo service not configured. Please check GOOGLE_VEO_CREDENTIALS environment variable.")

            duration = video_length or 5
            if duration <= 5:
                duration = 5
            elif duration <= 8:
                duration = 8
            else:
                duration = 8

            result = await google_veo_service.generate_video(
                prompt=prompt,
                duration_seconds=duration,
                aspect_ratio="16:9",
                job_id=job_id,
                include_audio=include_audio,
            )
            logger.info(f"Google Veo video generated: {result.get('url', '')[:60]}...")
            return result

    except openai.BadRequestError as e:
        logger.error(f"OpenAI API bad request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid request: {str(e)}",
        )
    except openai.RateLimitError as e:
        logger.error(f"OpenAI API rate limit: {e}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
        )
    except openai.APIStatusError as e:
        logger.error(f"OpenAI API status error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}",
        )
    except Exception as e:
        logger.error(f"Media generation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}",
        )
