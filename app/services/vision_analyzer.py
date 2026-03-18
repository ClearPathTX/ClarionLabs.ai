"""
Claude Vision Image Analyzer Service

Analyzes ad creative images using Claude Vision to extract visual features
that can be correlated with ad performance for pattern discovery.
"""

import os
import json
import base64
import httpx
from typing import Optional
from loguru import logger
from anthropic import Anthropic

# Initialize Anthropic client
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")


def get_anthropic_client() -> Anthropic:
    """Get Anthropic client instance."""
    if not ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not found in environment")
    return Anthropic(api_key=ANTHROPIC_API_KEY)


async def analyze_image_from_url(image_url: str) -> dict:
    """
    Analyze an ad image using Claude Vision.

    Args:
        image_url: URL to the image (presigned S3 URL)

    Returns:
        Dictionary with extracted visual features
    """
    try:
        # Download image and convert to base64
        async with httpx.AsyncClient() as client:
            response = await client.get(image_url, timeout=30.0)
            response.raise_for_status()
            image_data = base64.standard_b64encode(response.content).decode("utf-8")

            # Detect media type from content-type header or URL
            content_type = response.headers.get("content-type", "image/jpeg")
            if "png" in content_type or image_url.lower().endswith(".png"):
                media_type = "image/png"
            elif "gif" in content_type or image_url.lower().endswith(".gif"):
                media_type = "image/gif"
            elif "webp" in content_type or image_url.lower().endswith(".webp"):
                media_type = "image/webp"
            else:
                media_type = "image/jpeg"

        # Analyze with Claude Vision
        anthropic = get_anthropic_client()

        analysis_prompt = """Analyze this advertising image and extract visual features. Return a JSON object with these exact fields:

{
    "colors": {
        "dominant": [{"hex": "#XXXXXX", "name": "color name", "percentage": 0.0}],
        "temperature": "warm|cool|neutral",
        "contrast": "low|medium|high",
        "brightness": "dark|medium|bright"
    },
    "people": {
        "has_people": true|false,
        "count": 0,
        "has_faces": true|false,
        "face_count": 0,
        "emotions": ["emotion1", "emotion2"],
        "demographics": {"age_range": "XX-XX", "gender": "male|female|mixed"}
    },
    "text_overlay": {
        "has_text": true|false,
        "amount": "none|minimal|moderate|heavy",
        "readability": "poor|fair|good|excellent",
        "content": "extracted text or null"
    },
    "content": {
        "main_subject": "description of main subject",
        "objects": ["object1", "object2"],
        "scene_type": "indoor|outdoor|abstract|mixed"
    },
    "style": {
        "type": "photo|illustration|graphic|mixed",
        "quality": "low|medium|high|professional",
        "mood": "professional|casual|urgent|warm|hopeful|clinical|inspiring|calming",
        "complexity": "simple|moderate|complex"
    },
    "composition": {
        "layout": "centered|rule-of-thirds|asymmetric|full-bleed",
        "focal_point": "center|left|right|top|bottom",
        "whitespace": "minimal|moderate|abundant"
    },
    "branding": {
        "has_logo": true|false,
        "logo_position": "top-left|top-right|bottom-left|bottom-right|center|none",
        "brand_colors_visible": true|false
    },
    "ad_effectiveness_prediction": {
        "attention_grabbing": 1-10,
        "emotional_appeal": 1-10,
        "clarity_of_message": 1-10,
        "call_to_action_strength": 1-10,
        "overall_score": 1-10,
        "strengths": ["strength1", "strength2"],
        "weaknesses": ["weakness1", "weakness2"],
        "recommendations": ["recommendation1", "recommendation2"]
    }
}

Be thorough and accurate. Return ONLY the JSON object, no other text."""

        message = anthropic.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": image_data
                            }
                        },
                        {
                            "type": "text",
                            "text": analysis_prompt
                        }
                    ]
                }
            ]
        )

        # Parse the response
        response_text = message.content[0].text

        # Try to extract JSON from response
        try:
            # Handle potential markdown code blocks
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0]
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0]

            analysis = json.loads(response_text.strip())
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Claude response as JSON: {e}")
            logger.debug(f"Raw response: {response_text}")
            # Return a minimal valid response
            analysis = {
                "parse_error": True,
                "raw_response": response_text[:500]
            }

        return {
            "success": True,
            "analysis": analysis,
            "model": "claude-sonnet-4-20250514"
        }

    except Exception as e:
        logger.error(f"Error analyzing image: {e}")
        return {
            "success": False,
            "error": str(e),
            "analysis": None
        }


def flatten_analysis_to_features(analysis: dict) -> dict:
    """
    Flatten the nested analysis dict to a flat structure for database storage.

    Args:
        analysis: Nested analysis from Claude Vision

    Returns:
        Flat dictionary matching database columns
    """
    if not analysis or not analysis.get("success"):
        return {}

    data = analysis.get("analysis", {})

    colors = data.get("colors", {})
    people = data.get("people", {})
    text_overlay = data.get("text_overlay", {})
    content = data.get("content", {})
    style = data.get("style", {})
    composition = data.get("composition", {})
    branding = data.get("branding", {})

    return {
        # Colors
        "dominant_colors": json.dumps(colors.get("dominant", [])),
        "color_temperature": colors.get("temperature"),
        "contrast_level": colors.get("contrast"),
        "brightness": colors.get("brightness"),

        # People
        "has_people": people.get("has_people", False),
        "people_count": people.get("count", 0),
        "has_faces": people.get("has_faces", False),
        "face_count": people.get("face_count", 0),
        "emotions": json.dumps(people.get("emotions", [])),
        "demographics": json.dumps(people.get("demographics", {})),

        # Text
        "has_text_overlay": text_overlay.get("has_text", False),
        "text_amount": text_overlay.get("amount"),
        "text_readability": text_overlay.get("readability"),
        "text_content": text_overlay.get("content"),

        # Content
        "main_subject": content.get("main_subject"),
        "objects_detected": json.dumps(content.get("objects", [])),
        "scene_type": content.get("scene_type"),

        # Style
        "image_style": style.get("type"),
        "image_quality": style.get("quality"),
        "mood": style.get("mood"),
        "visual_complexity": style.get("complexity"),

        # Composition
        "layout_type": composition.get("layout"),
        "focal_point": composition.get("focal_point"),
        "whitespace_amount": composition.get("whitespace"),

        # Branding
        "has_logo": branding.get("has_logo", False),
        "logo_position": branding.get("logo_position"),
        "brand_colors_present": branding.get("brand_colors_visible", False),

        # Raw analysis
        "raw_analysis": json.dumps(data),
        "analysis_model": analysis.get("model", "claude-sonnet-4-20250514"),
        "analysis_confidence": 0.9  # Claude doesn't provide confidence, use default
    }


async def analyze_video_creative(
    thumbnail_url: str,
    video_engagement: dict,
) -> dict:
    """
    Analyze a video ad creative using its thumbnail + engagement metrics.

    Since Claude cannot watch videos, this pipeline:
    1. Analyzes the video thumbnail with Claude Vision (same base64 pipeline as images,
       with a video-context prompt)
    2. Embeds real viewer engagement rates into the prompt so Claude can calibrate
       its assessment against actual performance data.

    Args:
        thumbnail_url: Presigned S3 URL for the thumbnail
            (thumbnails/{account_id}/{video_id}_thumb.jpg)
        video_engagement: Pre-computed engagement metrics dict:
            {
                "hook_rate": float,          # p25_watched / impressions
                "midpoint_rate": float,      # p50_watched / impressions
                "completion_rate": float,    # p100_watched / impressions
                "thruplay_rate": float,      # thruplays / impressions
                "avg_watch_seconds": float,
                "total_impressions": int,
            }

    Returns:
        Dict with keys: success, analysis (nested), model, video_engagement.
    """
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(thumbnail_url, timeout=30.0)
            response.raise_for_status()
            image_data = base64.standard_b64encode(response.content).decode("utf-8")

        # Meta thumbnails are always JPEG
        media_type = "image/jpeg"

        hook_pct = round(video_engagement.get("hook_rate", 0) * 100, 1)
        mid_pct = round(video_engagement.get("midpoint_rate", 0) * 100, 1)
        comp_pct = round(video_engagement.get("completion_rate", 0) * 100, 1)
        thru_pct = round(video_engagement.get("thruplay_rate", 0) * 100, 1)
        avg_watch = round(video_engagement.get("avg_watch_seconds", 0), 1)
        impressions = video_engagement.get("total_impressions", 0)

        engagement_context = (
            f"\nVIDEO ENGAGEMENT METRICS (from actual viewer data, {impressions:,} impressions):\n"
            f"- Hook Rate (watched 25%+): {hook_pct}%\n"
            f"- Midpoint Rate (watched 50%+): {mid_pct}%\n"
            f"- Completion Rate (watched 100%): {comp_pct}%\n"
            f"- ThruPlay Rate (watched to end): {thru_pct}%\n"
            f"- Avg Watch Time: {avg_watch} seconds\n"
        ) if impressions > 0 else "\nNo engagement data available yet for this video.\n"

        analysis_prompt = f"""You are analyzing a VIDEO AD THUMBNAIL from a behavioral health facility marketing campaign on Meta (Facebook/Instagram).

This static thumbnail is what viewers see before clicking play. It is critical for hook rate.
{engagement_context}
Analyze this thumbnail and return a JSON object with these exact fields:

{{
    "colors": {{
        "dominant": [{{"hex": "#XXXXXX", "name": "color name", "percentage": 0.0}}],
        "temperature": "warm|cool|neutral",
        "contrast": "low|medium|high",
        "brightness": "dark|medium|bright"
    }},
    "people": {{
        "has_people": true,
        "count": 0,
        "has_faces": true,
        "face_count": 0,
        "emotions": ["emotion1"],
        "demographics": {{"age_range": "XX-XX", "gender": "male|female|mixed"}}
    }},
    "text_overlay": {{
        "has_text": true,
        "amount": "none|minimal|moderate|heavy",
        "readability": "poor|fair|good|excellent",
        "content": "extracted text or null"
    }},
    "content": {{
        "main_subject": "description",
        "objects": ["object1"],
        "scene_type": "indoor|outdoor|abstract|mixed"
    }},
    "style": {{
        "type": "photo|illustration|graphic|mixed",
        "quality": "low|medium|high|professional",
        "mood": "professional|casual|urgent|warm|hopeful|clinical|inspiring|calming",
        "complexity": "simple|moderate|complex"
    }},
    "composition": {{
        "layout": "centered|rule-of-thirds|asymmetric|full-bleed",
        "focal_point": "center|left|right|top|bottom",
        "whitespace": "minimal|moderate|abundant"
    }},
    "branding": {{
        "has_logo": true,
        "logo_position": "top-left|top-right|bottom-left|bottom-right|center|none",
        "brand_colors_visible": true
    }},
    "video_thumbnail_effectiveness": {{
        "stop_scroll_power": 1,
        "curiosity_gap": 1,
        "emotional_resonance": 1,
        "clarity_of_promise": 1,
        "overall_hook_score": 1,
        "thumbnail_strengths": ["strength1"],
        "thumbnail_weaknesses": ["weakness1"],
        "hook_rate_assessment": "Assessment of whether this thumbnail drives or hurts initial engagement based on the {hook_pct}% hook rate",
        "recommendations": ["recommendation1"]
    }}
}}

Return ONLY the JSON object, no other text."""

        anthropic = get_anthropic_client()

        message = anthropic.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": image_data,
                            },
                        },
                        {
                            "type": "text",
                            "text": analysis_prompt,
                        },
                    ],
                }
            ],
        )

        response_text = message.content[0].text

        try:
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0]
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0]
            analysis = json.loads(response_text.strip())
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse video analysis JSON: {e}")
            analysis = {"parse_error": True, "raw_response": response_text[:500]}

        return {
            "success": True,
            "analysis": analysis,
            "model": "claude-sonnet-4-20250514",
            "video_engagement": video_engagement,
        }

    except Exception as e:
        logger.error(f"Error analyzing video thumbnail: {e}")
        return {
            "success": False,
            "error": str(e),
            "analysis": None,
            "video_engagement": video_engagement,
        }


def flatten_video_analysis_to_features(analysis: dict, video_engagement: dict) -> dict:
    """
    Flatten video analysis + engagement metrics to ml_video_features column names.

    Args:
        analysis: Result dict from analyze_video_creative()
        video_engagement: Pre-computed engagement dict

    Returns:
        Flat dict matching ml_video_features columns.
    """
    if not analysis or not analysis.get("success"):
        return {}

    data = analysis.get("analysis", {})

    colors = data.get("colors", {})
    people = data.get("people", {})
    text_ov = data.get("text_overlay", {})
    content = data.get("content", {})
    style = data.get("style", {})
    composition = data.get("composition", {})
    branding = data.get("branding", {})

    return {
        # Colors
        "dominant_colors": json.dumps(colors.get("dominant", [])),
        "color_temperature": colors.get("temperature"),
        "contrast_level": colors.get("contrast"),
        "brightness": colors.get("brightness"),
        # People
        "has_people": people.get("has_people", False),
        "people_count": people.get("count", 0),
        "has_faces": people.get("has_faces", False),
        "face_count": people.get("face_count", 0),
        "emotions": json.dumps(people.get("emotions", [])),
        "demographics": json.dumps(people.get("demographics", {})),
        # Text
        "has_text_overlay": text_ov.get("has_text", False),
        "text_amount": text_ov.get("amount"),
        "text_readability": text_ov.get("readability"),
        "text_content": text_ov.get("content"),
        # Content
        "main_subject": content.get("main_subject"),
        "objects_detected": json.dumps(content.get("objects", [])),
        "scene_type": content.get("scene_type"),
        # Style
        "thumbnail_style": style.get("type"),
        "thumbnail_quality": style.get("quality"),
        "mood": style.get("mood"),
        "visual_complexity": style.get("complexity"),
        # Composition
        "layout_type": composition.get("layout"),
        "focal_point": composition.get("focal_point"),
        "whitespace_amount": composition.get("whitespace"),
        # Branding
        "has_logo": branding.get("has_logo", False),
        "logo_position": branding.get("logo_position"),
        "brand_colors_present": branding.get("brand_colors_visible", False),
        # Video engagement metrics
        "hook_rate": video_engagement.get("hook_rate", 0.0),
        "midpoint_rate": video_engagement.get("midpoint_rate", 0.0),
        "completion_rate": video_engagement.get("completion_rate", 0.0),
        "thruplay_rate": video_engagement.get("thruplay_rate", 0.0),
        "avg_watch_seconds": video_engagement.get("avg_watch_seconds", 0.0),
        # Raw analysis
        "raw_analysis": json.dumps(data),
        "analysis_model": analysis.get("model", "claude-sonnet-4-20250514"),
        "analysis_confidence": 0.9,
    }


async def analyze_and_compare_images(
    top_performer_urls: list[str],
    bottom_performer_urls: list[str]
) -> dict:
    """
    Analyze top and bottom performing images and find differences.

    Args:
        top_performer_urls: URLs of high-performing ad images
        bottom_performer_urls: URLs of low-performing ad images

    Returns:
        Comparison analysis with patterns
    """
    # Analyze all images
    top_analyses = []
    for url in top_performer_urls[:5]:  # Limit to 5 for cost
        result = await analyze_image_from_url(url)
        if result.get("success"):
            top_analyses.append(result["analysis"])

    bottom_analyses = []
    for url in bottom_performer_urls[:5]:
        result = await analyze_image_from_url(url)
        if result.get("success"):
            bottom_analyses.append(result["analysis"])

    # Use Claude to compare and find patterns
    anthropic = get_anthropic_client()

    comparison_prompt = f"""Compare these two groups of advertising images and identify what makes the top performers different.

TOP PERFORMERS (low CPL, high conversion):
{json.dumps(top_analyses, indent=2)}

BOTTOM PERFORMERS (high CPL, low conversion):
{json.dumps(bottom_analyses, indent=2)}

Analyze the differences and return a JSON object with:
{{
    "key_differences": [
        {{
            "feature": "feature name",
            "top_performers": "what top performers have",
            "bottom_performers": "what bottom performers have",
            "recommendation": "what to do"
        }}
    ],
    "winning_patterns": [
        {{
            "pattern": "description",
            "impact": "estimated impact on performance",
            "confidence": "high|medium|low"
        }}
    ],
    "avoid_patterns": [
        {{
            "pattern": "description",
            "reason": "why to avoid"
        }}
    ],
    "creative_recommendations": [
        "specific recommendation 1",
        "specific recommendation 2"
    ],
    "summary": "2-3 sentence summary of what works"
}}

Return ONLY the JSON object."""

    message = anthropic.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2000,
        messages=[{"role": "user", "content": comparison_prompt}]
    )

    response_text = message.content[0].text

    try:
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0]
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0]

        comparison = json.loads(response_text.strip())
    except json.JSONDecodeError:
        comparison = {"error": "Failed to parse comparison", "raw": response_text[:500]}

    return {
        "top_images_analyzed": len(top_analyses),
        "bottom_images_analyzed": len(bottom_analyses),
        "comparison": comparison
    }
