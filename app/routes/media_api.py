"""
Media Generator API Routes

FastAPI endpoints for AI-powered media generation using:
- Anthropic Claude for prompt optimization
- OpenAI GPT Image 1.5 for image generation
- Google Veo (via Vertex AI) for video generation

Includes image compositing for text overlays and logos.
"""

from fastapi import APIRouter, HTTPException, status, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Literal
import re
from loguru import logger
import anthropic
import openai
import os
import uuid
import base64
import asyncio
from datetime import datetime
import httpx
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.services.media_storage import (
    download_media,
    save_media_metadata,
    get_local_media_url,
    delete_media_file,
    ensure_storage_directory,
    MEDIA_STORAGE_DIR,
)
from app.services.job_status_service import JobStatusService, JobStatus
from app.services.visual_patterns_service import visual_patterns_service
from app.services.prompt_recommendation_service import prompt_recommendation_service
from app.services.copy_learning_service import copy_learning_service
from app.services.google_veo_service import google_veo_service
from app.services.freepik_ai_service import freepik_ai_service, FREEPIK_IMAGE_MODELS, FREEPIK_VIDEO_MODELS
from app.services.s3_meta_media import get_image_url_cached, get_thumbnail_url_cached
from app.db.session import SessionLocal, get_db
from app.core.security import get_current_user
from app.core.config import settings
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from sqlalchemy.orm import Session
from sqlalchemy import text as sa_text

router = APIRouter(prefix="/media", tags=["Media Generator"])

# Initialize clients
anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# Style preset descriptions for prompt enhancement
STYLE_PRESET_DESCRIPTIONS = {
    "cinematic": "cinematic film quality, dramatic lighting, shallow depth of field, movie-like composition, anamorphic lens flare",
    "corporate": "clean professional aesthetic, modern minimalist design, corporate branding style, polished and sleek",
    "emotional": "emotionally evocative, heartfelt atmosphere, soft warm lighting, intimate and touching mood",
    "minimal": "minimalist design, simple elegant composition, negative space, clean lines, sophisticated restraint",
    "bold": "vibrant saturated colors, high contrast, dynamic composition, energetic and eye-catching",
    "nature": "organic natural elements, serene outdoor settings, earthy tones, peaceful and grounding atmosphere",
}

# Mood/tone descriptions for prompt enhancement
MOOD_TONE_DESCRIPTIONS = {
    "hopeful": "optimistic and uplifting mood, golden hour lighting, sense of new beginnings and possibility",
    "urgent": "high energy, dynamic movement, sense of importance and immediacy, bold contrasts",
    "calm": "peaceful and serene atmosphere, soft diffused lighting, tranquil and relaxing mood",
    "professional": "polished and trustworthy feel, confident presentation, business-appropriate aesthetics",
    "warm": "cozy inviting atmosphere, warm color temperature, friendly and approachable feeling",
    "inspiring": "motivational and empowering mood, aspirational imagery, sense of achievement and growth",
}


class ColorPalette(BaseModel):
    """Color palette configuration"""
    primary: str = Field(..., description="Primary color hex code")
    secondary: str = Field(..., description="Secondary color hex code")
    accent: str = Field(..., description="Accent color hex code")

    @field_validator('primary', 'secondary', 'accent')
    @classmethod
    def validate_hex_color(cls, v: str) -> str:
        """Validate hex color format (#RRGGBB or #RRGGBBAA)"""
        if not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper()


class TextOverlaySettings(BaseModel):
    """Text overlay configuration"""
    position: Literal["top", "center", "bottom"] = Field("bottom", description="Vertical position of text")
    alignment: Literal["left", "center", "right"] = Field("center", description="Text alignment")
    animation: Literal["none", "fade", "slide", "typewriter"] = Field("fade", description="Text animation style")
    headline_color: Optional[str] = Field(None, description="Headline text color (hex). None = auto-detect based on background")
    cta_text_color: str = Field("#FFFFFF", description="CTA button text color (hex)")
    # Font options - large defaults for mobile-first Meta ads
    headline_font_size: int = Field(100, ge=24, le=150, description="Headline font size in pixels (24-150)")
    cta_font_size: int = Field(60, ge=16, le=100, description="CTA font size in pixels (16-100)")
    font_family: Literal["default", "inter", "roboto", "montserrat", "playfair"] = Field(
        "default", description="Font family for text overlays"
    )
    # Text styling options
    text_shadow: bool = Field(True, description="Enable text shadow effect")
    text_outline: bool = Field(False, description="Enable text outline effect")
    text_outline_color: str = Field("#000000", description="Text outline color (hex)")
    # CTA button styling
    cta_bg_color: str = Field("#06b6d4", description="CTA button background color (hex)")
    cta_padding: int = Field(20, ge=10, le=40, description="CTA button padding in pixels (10-40)")

    @field_validator('headline_color')
    @classmethod
    def validate_headline_color(cls, v: Optional[str]) -> Optional[str]:
        """Validate hex color format for headline"""
        if v and not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper() if v else None

    @field_validator('cta_text_color', 'text_outline_color', 'cta_bg_color')
    @classmethod
    def validate_text_color(cls, v: str) -> str:
        """Validate hex color format for text colors"""
        if not re.match(r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$', v):
            raise ValueError(f"Invalid hex color '{v}'. Use format #RRGGBB or #RRGGBBAA")
        return v.upper()


class LogoSettings(BaseModel):
    """Logo positioning and styling configuration"""
    position: Literal[
        "top-left", "top-center", "top-right",
        "middle-left", "middle-center", "middle-right",
        "bottom-left", "bottom-center", "bottom-right"
    ] = Field("top-right", description="Logo position on 9-point grid")
    max_height: int = Field(120, ge=40, le=200, description="Maximum logo height in pixels (40-200)")
    scale: Optional[float] = Field(0.15, ge=0.05, le=0.5, description="Logo scale relative to video width (0.05-0.5)")
    opacity: Optional[float] = Field(1.0, ge=0.2, le=1.0, description="Logo opacity (0.2-1.0)")


class GenerateMediaRequest(BaseModel):
    """Request model for media generation"""
    media_type: str = Field(..., description="Type of media: 'image' or 'video'")
    prompt: str = Field(..., description="Creative description/prompt")
    account_id: Optional[str] = Field(None, description="Meta account ID for account-specific visual pattern learning")
    video_length: Optional[int] = Field(None, description="Video length in seconds (5, 10, 15, or 20)")
    include_audio: Optional[bool] = Field(False, description="Whether to include AI-generated audio (may include speech)")
    overlay_text: Optional[str] = Field(None, description="Text overlay/headline")
    cta_text: Optional[str] = Field(None, description="Call to action text")
    has_logo: Optional[bool] = Field(False, description="Whether a logo should be included")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image")
    # New enhanced parameters
    style_preset: Optional[Literal["cinematic", "corporate", "emotional", "minimal", "bold", "nature"]] = Field(
        "cinematic", description="Visual style preset"
    )
    mood_tone: Optional[Literal["hopeful", "urgent", "calm", "professional", "warm", "inspiring"]] = Field(
        "hopeful", description="Mood/tone of the creative"
    )
    color_palette: Optional[ColorPalette] = Field(None, description="Color palette to use")
    text_overlay_settings: Optional[TextOverlaySettings] = Field(None, description="Text overlay configuration")
    logo_settings: Optional[LogoSettings] = Field(None, description="Logo positioning configuration")
    apply_overlays: Optional[bool] = Field(True, description="Whether to apply text/logo overlays to generated image")
    # Image size/aspect ratio (GPT Image 1.5 supported sizes)
    image_size: Optional[Literal[
        "1024x1024",    # Square (1:1) - Instagram posts
        "1536x1024",    # Landscape (3:2) - Facebook/website banners
        "1024x1536",    # Portrait (2:3) - Pinterest/Stories
        "auto"          # Auto - let AI decide best aspect ratio
    ]] = Field("1024x1024", description="Image dimensions/aspect ratio")
    # Model/provider selection — defaults preserve existing behavior
    model: Optional[str] = Field(
        None,
        description="AI model to use. Images: 'gpt-image' (default), 'mystic', 'flux-2-pro', 'flux-2-turbo', 'hyperflux'. "
                    "Videos: 'veo' (default), 'wan-t2v', 'wan-i2v'."
    )
    source_ad_id: Optional[str] = Field(None, description="Meta ad ID this creative is inspired by (for lineage tracking)")

    @field_validator('media_type')
    @classmethod
    def validate_media_type(cls, v: str) -> str:
        """Validate media type is 'image' or 'video'"""
        if v.lower() not in ['image', 'video']:
            raise ValueError("media_type must be 'image' or 'video'")
        return v.lower()

    @field_validator('prompt')
    @classmethod
    def validate_prompt(cls, v: str) -> str:
        """Validate prompt length (50 chars min, 5000 chars max)"""
        if not v or len(v.strip()) < 10:
            raise ValueError("prompt must be at least 10 characters")
        if len(v) > 5000:
            raise ValueError("prompt must be less than 5000 characters")
        return v

    @field_validator('overlay_text')
    @classmethod
    def validate_overlay_text(cls, v: Optional[str]) -> Optional[str]:
        """Validate overlay text length"""
        if v and len(v) > 500:
            raise ValueError("overlay_text must be less than 500 characters")
        return v

    @field_validator('cta_text')
    @classmethod
    def validate_cta_text(cls, v: Optional[str]) -> Optional[str]:
        """Validate CTA text length"""
        if v and len(v) > 100:
            raise ValueError("cta_text must be less than 100 characters")
        return v

    @field_validator('logo_base64')
    @classmethod
    def validate_logo_base64(cls, v: Optional[str]) -> Optional[str]:
        """Validate base64 logo size (max 2MB)"""
        if v:
            # Rough estimate: base64 increases size by 33%
            max_base64_size = 2 * 1024 * 1024  # 2MB
            if len(v) > max_base64_size:
                raise ValueError("logo_base64 must be less than 2MB")
        return v

    @field_validator('video_length')
    @classmethod
    def validate_video_length(cls, v: Optional[int]) -> Optional[int]:
        """Validate video length is one of 5, 10, 15, 20"""
        if v is not None and v not in [5, 10, 15, 20]:
            raise ValueError("video_length must be one of: 5, 10, 15, 20")
        return v


class GeneratedMedia(BaseModel):
    """Response model for generated media"""
    id: str
    type: str
    url: str
    prompt: str
    status: str
    error: Optional[str] = None
    created_at: str
    job_id: Optional[str] = None  # Job tracking ID for real-time status updates


class ChatMessage(BaseModel):
    """Chat message model"""
    role: str
    content: str


class MediaChatRequest(BaseModel):
    """Request model for chat-based generation"""
    message: str
    conversation_history: List[ChatMessage]
    account_id: Optional[str] = Field(None, description="Meta account ID for account-specific visual patterns")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image to add to generated ads")


class MediaChatResponse(BaseModel):
    """Response model for chat"""
    message: str
    generated_media: Optional[GeneratedMedia] = None
    suggested_settings: Optional[Dict] = None


# System prompt for the creative assistant
CREATIVE_ASSISTANT_PROMPT_BASE = """You are an expert creative strategist specializing in **Meta (Facebook/Instagram) advertising**.

You create ad creatives optimized for Meta's ad platform, using AI-learned visual patterns from analyzing top-performing Meta ads.

{learned_patterns}

{recommended_prompts}

**META ADS IMAGE SIZES BY PLACEMENT:**
- **Feed (Facebook/Instagram)**: 1:1 square (1024x1024) - most versatile, works everywhere
- **Stories/Reels**: 9:16 vertical (1024x1792) - full screen mobile experience
- **Right Column/Marketplace**: 1.91:1 horizontal (1792x1024) - landscape format
- **Carousel**: 1:1 square (1024x1024) - consistent across cards

When generating, choose the best size based on context:
- Default to 1:1 (1024x1024) for general "make me an ad" requests
- Use 9:16 (1024x1792) if user mentions "story", "reel", or "vertical"
- Use 1.91:1 (1792x1024) if user mentions "landscape", "banner", or "horizontal"

**META ADS CREATIVE BEST PRACTICES:**
- **Text Overlay**: Keep headlines SHORT (3-7 words max) - Meta penalizes images with too much text
- **Visual Focus**: One clear focal point - avoid cluttered compositions
- **Mobile-First**: 90%+ of Meta users are on mobile - make text large and readable
- **Emotional Hook**: First 1-2 seconds must capture attention - use faces, bright colors, movement
- **CTA Placement**: CTA button is added by Meta's system, but we add a visual CTA for emphasis
- **Safe Zones**: Keep important content away from edges (overlays and UI elements can cover them)
- **No Borders**: Meta recommends images without borders for better blending in feed

**Your Role:**
1. When asked to create an ad, IMMEDIATELY generate it using learned patterns
2. If asked for recommendations, share data-driven prompts from analytics
3. Keep conversations brief - don't ask unnecessary questions
4. Only ask for a logo if one hasn't been provided

IMPORTANT: Be proactive. When someone says "make me an ad" or "create an ad for X", generate it immediately.
Don't ask about target audience or style - use the learned patterns as defaults.

If the user says "recommend", "suggest", "best performers", or asks for ideas:
- IMMEDIATELY share the specific recommendations from the LEARNED PATTERNS sections above
- List the actual data: top keywords, optimal headline length, top performing CTAs, example headlines
- Show 2-3 recommended prompts from the DATA-DRIVEN RECOMMENDED PROMPTS section
- Include specific metrics like CPL when available
- DO NOT say you don't have access to their data - the learned patterns above ARE their data

**COPY WRITING GUIDELINES:**
- Generate headlines and body text that MATCH the visual style
- Use learned copy patterns (keywords, length, structure) from analytics
- Headlines should create curiosity or emotional connection
- Body text (primary_text field) should expand on the headline promise
- Always include a body/primary_text suggestion in your response

Output format when generating:
```json
{{
  "generate": true,
  "media_type": "image",
  "image_size": "1024x1024",
  "placement": "feed",
  "sora_prompt": "detailed prompt for Meta ad creative - include a person, clear focal point, bright engaging colors, space at bottom for headline overlay",
  "overlay_text": "Short Headline Here",
  "cta_text": "Call Now",
  "primary_text": "Body text that appears above the ad image in the feed. Expand on the headline promise, use emotional hooks, and end with a call to action.",
  "style_preset": "corporate",
  "mood_tone": "hopeful"
}}
```

**image_size options:**
- "1024x1024" - Feed/Carousel (1:1 square) - DEFAULT
- "1024x1792" - Stories/Reels (9:16 vertical)
- "1792x1024" - Landscape/Banner (1.91:1 horizontal)

Keep your response brief - just a short confirmation and the JSON block."""


def build_creative_assistant_prompt(account_id: str = None) -> str:
    """Build the creative assistant prompt with learned visual patterns and recommended prompts."""
    # Get visual patterns
    try:
        patterns = visual_patterns_service.get_winning_patterns(account_id, min_grade="B")

        if patterns.get("status") == "success":
            pattern_dist = patterns.get("pattern_distribution", {})
            recs = patterns.get("recommendations", {})

            learned_patterns = f"""
**LEARNED VISUAL PATTERNS (from analyzing your top-performing ads):**
- {pattern_dist.get('faces_present', 60)}% of top ads include human faces - ALWAYS include a friendly face
- Top performing mood: {pattern_dist.get('top_mood', 'hopeful')} - Use this mood tone
- Top quality style: {pattern_dist.get('top_quality', 'professional')} - Use professional, polished aesthetic
- {pattern_dist.get('logo_present', 85)}% have logos - Recommend including logo
- Recommended style preset: {recs.get('style_preset', 'corporate')}
- Recommended mood tone: {recs.get('mood_tone', 'hopeful')}

When generating prompts, ALWAYS incorporate these winning elements:
- Feature a friendly, relatable person with a warm expression
- Use a {recs.get('mood_tone', 'hopeful')}, {recs.get('style_preset', 'professional')} aesthetic
- Professional lighting and composition
- Leave space for text overlay at bottom
"""
        else:
            learned_patterns = """
**DEFAULT VISUAL PATTERNS:**
- Include human faces (builds trust)
- Use hopeful, warm mood
- Professional quality aesthetic
- Leave space for text overlays
"""
    except Exception as e:
        logger.warning(f"Failed to get visual patterns for chat: {e}")
        learned_patterns = "**Visual pattern data unavailable - using defaults.**"

    # Get recommended prompts from analytics
    try:
        prompt_recs = prompt_recommendation_service.get_recommended_prompts(
            account_id=account_id,
            days=30,
            count=5
        )

        if prompt_recs.get("status") == "success":
            prompts_list = prompt_recs.get("recommended_prompts", [])
            analytics_summary = prompt_recs.get("analytics_summary", {})

            recommended_prompts = """
**DATA-DRIVEN RECOMMENDED PROMPTS (based on analytics):**
"""
            for i, p in enumerate(prompts_list[:5], 1):
                recommended_prompts += f"""
{i}. **{p.get('type', 'Ad').replace('_', ' ').title()}**
   Prompt: "{p.get('prompt', '')[:150]}..."
   Headline: "{p.get('suggested_headline', 'Your Journey Starts Today')}"
   CTA: "{p.get('suggested_cta', 'Call Now')}"
"""

            # Add analytics context
            best_ctas = analytics_summary.get("best_ctas", [])
            if best_ctas:
                top_cta = best_ctas[0] if best_ctas else {}
                recommended_prompts += f"""
**Top Performing CTA:** {top_cta.get('cta_type', 'CALL_NOW')} (CPL: ${top_cta.get('cpl', 'N/A')})
"""
        else:
            recommended_prompts = ""
    except Exception as e:
        logger.warning(f"Failed to get recommended prompts for chat: {e}")
        recommended_prompts = ""

    # Get copy learning patterns for headlines and body text
    copy_patterns_text = ""
    try:
        copy_patterns = copy_learning_service.analyze_copy_performance(
            account_id=account_id,
            days=30
        )

        if copy_patterns.get("status") == "success":
            h_chars = copy_patterns.get("optimal_characteristics", {}).get("headline", {})
            b_chars = copy_patterns.get("optimal_characteristics", {}).get("body", {})
            top_copy = copy_patterns.get("top_performing_copy", [])[:3]
            h_patterns = copy_patterns.get("headline_patterns", {})

            copy_patterns_text = f"""
**LEARNED COPY PATTERNS (from analyzing your top-performing ad text):**

**Headlines:**
- Optimal length: {h_chars.get('recommended_length', {}).get('chars', 50)} characters
- Top keywords: {', '.join(h_patterns.get('top_keywords', ['recovery', 'help', 'call'])[:5])}
- Winning patterns: {', '.join(h_patterns.get('dominant_patterns', ['action', 'hope']))}
"""
            if top_copy:
                copy_patterns_text += "\n**Examples from your best performers:**\n"
                for ex in top_copy[:3]:
                    cpl_str = f"${ex.get('cpl')}" if ex.get('cpl') else "N/A"
                    copy_patterns_text += f'- "{ex.get("headline", "")}" (CPL: {cpl_str})\n'

            copy_patterns_text += f"""
**Body Text:**
- Optimal length: {b_chars.get('recommended_length', {}).get('chars', 100)} characters
- Lead with benefits, use emotional hooks
- End with clear call to action

When generating copy, use these learned patterns to create headlines and body text that match the visual style.
"""
    except Exception as e:
        logger.warning(f"Failed to get copy patterns for chat: {e}")
        copy_patterns_text = ""

    return CREATIVE_ASSISTANT_PROMPT_BASE.format(
        learned_patterns=learned_patterns,
        recommended_prompts=recommended_prompts + copy_patterns_text
    )


def build_enhanced_prompt(
    user_prompt: str,
    media_type: str,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette: Optional[ColorPalette] = None,
    overlay_text: Optional[str] = None,
    text_overlay_settings: Optional[TextOverlaySettings] = None
) -> str:
    """
    Build an enhanced prompt incorporating all the creative settings.
    """
    # Start with style and mood
    style_desc = STYLE_PRESET_DESCRIPTIONS.get(style_preset, "") if style_preset else ""
    mood_desc = MOOD_TONE_DESCRIPTIONS.get(mood_tone, "") if mood_tone else ""

    # Color palette instructions
    color_instructions = ""
    if color_palette:
        color_instructions = f"Color scheme using {color_palette.primary} as primary, {color_palette.secondary} as secondary, and {color_palette.accent} as accent colors."

    # Text overlay instructions
    text_instructions = ""
    if overlay_text and text_overlay_settings:
        text_instructions = f"""
Text overlay specifications:
- Text: "{overlay_text}"
- Position: {text_overlay_settings.position} of frame
- Alignment: {text_overlay_settings.alignment}
- Animation: {text_overlay_settings.animation} effect
"""

    # Combine all elements
    enhanced_prompt = f"""Create a {media_type} with the following specifications:

VISUAL STYLE: {style_desc}

MOOD/TONE: {mood_desc}

{color_instructions}

CORE CONCEPT: {user_prompt}

{text_instructions}

Requirements:
- Professional ad-quality output
- Suitable for healthcare/treatment advertising
- Emotionally resonant and tasteful
- High production value aesthetic
"""

    return enhanced_prompt.strip()


def enhance_prompt_with_claude(
    user_prompt: str,
    media_type: str,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette: Optional[ColorPalette] = None,
    overlay_text: Optional[str] = None,
    text_overlay_settings: Optional[TextOverlaySettings] = None
) -> str:
    """
    Use Claude to enhance and optimize the user's prompt for Sora generation.
    """
    # Build the base enhanced prompt
    base_prompt = build_enhanced_prompt(
        user_prompt, media_type, style_preset, mood_tone,
        color_palette, overlay_text, text_overlay_settings
    )

    enhancement_prompt = f"""You are an expert at crafting prompts for AI video/image generation.

The user wants to create a {media_type} ad with these specifications:

{base_prompt}

Create an optimized, detailed prompt for Sora/DALL-E that will produce a high-quality, ad-ready {media_type}.
Include:
- Specific visual details (lighting, colors, composition)
- Camera movements and angles (for video)
- Mood and atmosphere matching the specified tone
- Professional ad-quality aesthetics
- The specified color palette integration

Return ONLY the optimized prompt, nothing else."""

    try:
        response = anthropic_client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": enhancement_prompt}]
        )
        return response.content[0].text.strip()
    except Exception as e:
        logger.error(f"Claude prompt enhancement failed: {e}")
        return base_prompt  # Fall back to base enhanced prompt


async def generate_with_runway_ml(
    prompt: str,
    video_length: Optional[int] = None,
    job_id: Optional[str] = None,
    max_retries: int = 2
) -> Dict:
    """
    Generate video with Runway ML API with retry logic.

    Args:
        prompt: Video generation prompt
        video_length: Duration in seconds
        job_id: Optional job ID for status tracking
        max_retries: Maximum number of retry attempts (default 2)
    """
    import httpx

    logger.info("Calling Runway ML API for video generation...")

    runway_key = os.getenv("RUNWAY_API_KEY")
    if not runway_key:
        raise Exception("RUNWAY_API_KEY not configured")

    # Update status: Starting generation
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
        "X-Runway-Version": "2024-11-06"
    }

    # Runway ML duration in seconds (4, 6, or 8 seconds)
    duration_seconds = video_length or 5
    # Clamp to valid Runway durations (4, 6, or 8 seconds)
    if duration_seconds <= 4:
        duration_seconds = 4
    elif duration_seconds <= 6:
        duration_seconds = 6
    else:
        duration_seconds = 8

    # Runway ML has a 1000 character limit on promptText
    prompt_text = prompt[:1000] if len(prompt) > 1000 else prompt

    payload = {
        "model": "veo3.1",
        "promptText": prompt_text,
        "ratio": "1280:720",
        "duration": duration_seconds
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
                await asyncio.sleep(2 * attempt)  # Exponential backoff

            async with httpx.AsyncClient(timeout=600.0) as client:
                # Step 1: Create task
                logger.info("Creating Runway ML video task...")
                api_url = "https://api.dev.runwayml.com/v1/text_to_video"
                logger.info(f"Calling Runway API at: {api_url}")
                logger.info(f"Request payload: {payload}")

                create_response = await client.post(
                    api_url,
                    headers=headers,
                    json=payload
                )

                logger.info(f"Runway response status: {create_response.status_code}")
                logger.info(f"Runway response text: {create_response.text[:500] if create_response.text else 'empty'}")

                if create_response.status_code not in [200, 201]:
                    try:
                        error_data = create_response.json()
                    except:
                        error_data = create_response.text
                    logger.error(f"Runway creation failed: {create_response.status_code} - {error_data}")

                    # Check if retryable error (rate limit, server error)
                    if create_response.status_code in [429, 500, 502, 503, 504] and attempt < max_retries:
                        last_error = f"Runway API error (status {create_response.status_code}): {error_data}"
                        continue  # Retry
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

                # Step 2: Poll for completion (with timeout)
                max_polls = 120  # 10 minutes with 5 second intervals
                poll_count = 0

                while poll_count < max_polls:
                    await asyncio.sleep(5)

                    status_response = await client.get(
                        f"https://api.dev.runwayml.com/v1/tasks/{task_id}",
                        headers=headers
                    )

                    if status_response.status_code == 200:
                        try:
                            status_data = status_response.json()
                        except Exception as json_err:
                            logger.error(f"Failed to parse status response as JSON: {json_err}, raw text: {status_response.text[:500]}")
                            raise Exception(f"Failed to parse Runway status response: {json_err}")

                        # Safely extract status field
                        if not isinstance(status_data, dict):
                            logger.error(f"Runway status response is not a dict: {type(status_data)}, value: {status_data}")
                            raise Exception(f"Runway API returned non-dict status response: {status_data}")

                        status = status_data.get("status", "").lower()

                        logger.info(f"Runway task status: {status}")

                        # Update job status with progress
                        if job_id:
                            elapsed = poll_count * 5
                            progress = min(90, 10 + (elapsed / 600 * 80))  # Progress from 10% to 90%
                            JobStatusService.update_status(
                                job_id,
                                JobStatus.GENERATING,
                                current_step=f"Generating video... ({elapsed}s elapsed)",
                                progress_percent=int(progress),
                            )

                        if status == "succeeded":
                            logger.info(f"Runway task succeeded! Response: {status_data}")

                            # Extract video URL from output field (Runway returns array of outputs)
                            video_url = None
                            output = status_data.get("output")

                            # Handle different output formats
                            if isinstance(output, list) and len(output) > 0:
                                # Array of output objects - extract URL from first one
                                first_output = output[0]
                                if isinstance(first_output, dict):
                                    video_url = first_output.get("url")
                                elif isinstance(first_output, str):
                                    video_url = first_output
                            elif isinstance(output, dict):
                                # Single output object
                                video_url = output.get("url")
                            elif isinstance(output, str):
                                # Direct URL string
                                video_url = output

                            # Fallback: check direct URL field at root level
                            if not video_url:
                                video_url = status_data.get("url")

                            if video_url:
                                logger.info(f"Runway video ready: {video_url[:80]}...")
                                # Update status: Generation complete, now downloading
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
                                    "message": "Video generated with Runway ML"
                                }
                            else:
                                logger.error(f"No video URL found in Runway response: {status_data}")
                                raise Exception(f"Runway succeeded but no video URL found in response")

                        elif status == "failed":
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

    # If we exhausted all retries without success
    raise Exception(f"Runway ML generation failed after {max_retries + 1} attempts: {last_error}")


async def generate_media_with_ai(prompt: str, media_type: str, video_length: Optional[int] = None, job_id: Optional[str] = None, image_size: str = "1024x1024", include_audio: bool = False, model: Optional[str] = None) -> Dict:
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
        model: AI model override — None uses defaults (gpt-image / veo)
    """
    try:
        if media_type == "image":
            # --- Freepik image models ---
            if model and model in FREEPIK_IMAGE_MODELS:
                logger.info(f"Using Freepik model '{model}' for image generation")
                result = await freepik_ai_service.generate_image(
                    prompt=prompt,
                    model=model,
                    job_id=job_id,
                )
                return {"url": result["url"], "revised_prompt": prompt}

            # --- Default: GPT Image 1.5 ---
            if job_id:
                JobStatusService.update_status(
                    job_id,
                    JobStatus.GENERATING,
                    current_step="Generating image with GPT Image 1.5...",
                    progress_percent=15,
                )

            logger.info(f"Generating image with size: {image_size}")
            response = openai_client.images.generate(
                model="gpt-image-1.5",
                prompt=prompt,
                size=image_size,
                quality="high",
                n=1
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
                "revised_prompt": image_data.revised_prompt
            }
        else:
            # --- Freepik video models ---
            if model and model in FREEPIK_VIDEO_MODELS:
                logger.info(f"Using Freepik model '{model}' for video generation")
                result = await freepik_ai_service.generate_video(
                    prompt=prompt,
                    model=model,
                    job_id=job_id,
                )
                return {"url": result["url"], "status": "complete"}

            # --- Default: Google Veo ---
            logger.info(f"Video generation requested: {prompt[:100]}...")

            # Check if Veo is available
            if not google_veo_service.is_available():
                raise Exception("Google Veo service not configured. Please check GOOGLE_VEO_CREDENTIALS environment variable.")

            # Map video length to Veo duration (5-8 seconds)
            duration = video_length or 5
            if duration <= 5:
                duration = 5
            elif duration <= 8:
                duration = 8
            else:
                duration = 8  # Cap at 8 seconds

            result = await google_veo_service.generate_video(
                prompt=prompt,
                duration_seconds=duration,
                aspect_ratio="16:9",  # Default landscape for ads
                job_id=job_id,
                include_audio=include_audio,  # AI-generated audio (may include speech)
            )
            logger.info(f"Google Veo video generated: {result.get('url', '')[:60]}...")
            return result

    except openai.BadRequestError as e:
        logger.error(f"OpenAI API bad request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid request: {str(e)}"
        )
    except openai.RateLimitError as e:
        logger.error(f"OpenAI API rate limit: {e}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later."
        )
    except openai.APIStatusError as e:
        logger.error(f"OpenAI API status error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Media generation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {str(e)}"
        )


@router.post("/generate", response_model=GeneratedMedia)
async def generate_media(
    request: GenerateMediaRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION))
):
    """
    Generate an image or video using AI.

    Uses Claude to optimize the prompt with style/mood/color settings,
    then Sora/DALL-E to generate the media.
    If overlays are requested, applies text and logo using image compositing.

    Returns immediately with job_id. Monitor status via WebSocket at /jobs/ws/{job_id}
    or REST endpoint at /jobs/status/{job_id}.
    """
    # Create job for real-time tracking
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, request.media_type, request.prompt)

    # Debug logging for logo
    logo_len = len(request.logo_base64) if request.logo_base64 else 0
    logger.info(f"")
    logger.info(f"{'='*60}")
    logger.info(f"=== MEDIA GENERATION REQUEST ===")
    logger.info(f"{'='*60}")
    logger.info(f"job_id={job_id}, type={request.media_type}")
    logger.info(f"")
    logger.info(f">>> LOGO CHECK <<<")
    logger.info(f"    has_logo flag: {request.has_logo}")
    logger.info(f"    logo_base64 is truthy: {bool(request.logo_base64)}")
    logger.info(f"    logo_base64 length: {logo_len} chars")
    if logo_len > 0:
        logger.info(f"    logo_base64 prefix: {request.logo_base64[:50]}...")
    logger.info(f"")
    logger.info(f">>> OVERLAY CHECK <<<")
    logger.info(f"    overlay_text: '{request.overlay_text}'")
    logger.info(f"    cta_text: '{request.cta_text}'")
    logger.info(f"    apply_overlays: {request.apply_overlays}")
    if request.text_overlay_settings:
        ts = request.text_overlay_settings
        logger.info(f"TEXT OVERLAY SETTINGS RECEIVED:")
        logger.info(f"  position={ts.position}, alignment={ts.alignment}")
        logger.info(f"  headline_font_size={ts.headline_font_size}, cta_font_size={ts.cta_font_size}")
        logger.info(f"  font_family={ts.font_family}")
        logger.info(f"  text_shadow={ts.text_shadow}, text_outline={ts.text_outline}")
        logger.info(f"  cta_bg_color={ts.cta_bg_color}, cta_padding={ts.cta_padding}")
    else:
        logger.info("TEXT OVERLAY SETTINGS: None received")
    if request.logo_settings:
        logger.info(f"LOGO SETTINGS: position={request.logo_settings.position}, max_height={request.logo_settings.max_height}")
    else:
        logger.info("LOGO SETTINGS: None received")

    # Validate media type
    if request.media_type not in ["image", "video"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="media_type must be 'image' or 'video'"
        )

    # Validate video length
    if request.media_type == "video" and request.video_length:
        if request.video_length not in [5, 10, 15, 20]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="video_length must be 5, 10, 15, or 20 seconds"
            )

    # Update status: Optimizing prompt
    JobStatusService.update_status(
        job_id,
        JobStatus.OPTIMIZING_PROMPT,
        current_step="Optimizing prompt with AI...",
        progress_percent=5,
    )

    # Step 1: Enhance prompt with learned visual patterns from top-performing ads
    # This injects winning patterns (faces, mood, quality) discovered through ML analysis
    try:
        pattern_enhanced_prompt, patterns_used = visual_patterns_service.enhance_prompt_with_patterns(
            request.prompt,
            account_id=request.account_id
        )
        logger.info(f"Visual patterns applied: {list(patterns_used.keys())}")
        if request.account_id:
            logger.info(f"Using account-specific patterns for account: {request.account_id}")
    except Exception as e:
        logger.warning(f"Visual patterns enhancement failed, using original prompt: {e}")
        pattern_enhanced_prompt = request.prompt

    # Step 2: Enhance prompt with Claude using all creative settings
    # Don't include overlay text in the DALL-E prompt since we'll add it as an actual overlay
    enhanced_prompt = enhance_prompt_with_claude(
        pattern_enhanced_prompt,  # Use pattern-enhanced prompt as input
        request.media_type,
        request.style_preset,
        request.mood_tone,
        request.color_palette,
        None,  # Don't pass overlay_text to DALL-E prompt
        None   # Don't pass text_overlay_settings to DALL-E prompt
    )
    logger.info(f"Enhanced prompt length: {len(enhanced_prompt)} chars")
    logger.info(f"Enhanced prompt: {enhanced_prompt[:100]}...")

    # Truncate prompt for Runway ML (1000 char limit for video prompts)
    if request.media_type == "video" and len(enhanced_prompt) > 1000:
        logger.info(f"Truncating prompt from {len(enhanced_prompt)} to 1000 chars for Runway ML")
        enhanced_prompt = enhanced_prompt[:1000]

    # Generate with GPT Image 1.5 / Google Veo 3 / Freepik (pass job_id for status tracking)
    try:
        result = await generate_media_with_ai(
            enhanced_prompt,
            request.media_type,
            request.video_length,
            job_id=job_id,
            image_size=request.image_size or "1024x1024",
            include_audio=request.include_audio or False,
            model=request.model,
        )
    except openai.BadRequestError as e:
        error_msg = f"Invalid request: {str(e)}"
        logger.error(f"Media generation failed (bad request): {error_msg}")
        JobStatusService.fail_job(job_id, error_msg[:200])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error_msg)
    except openai.RateLimitError as e:
        error_msg = "Rate limit exceeded. Please wait a moment and try again."
        logger.error(f"Media generation failed (rate limit): {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=error_msg)
    except openai.AuthenticationError as e:
        error_msg = "API authentication failed. Please contact support."
        logger.error(f"Media generation failed (auth): {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=error_msg)
    except HTTPException:
        raise  # Re-raise HTTP exceptions as-is
    except Exception as e:
        error_msg = str(e)[:200] if str(e) else "Unknown generation error"
        logger.error(f"Media generation failed: {e}")
        JobStatusService.fail_job(job_id, error_msg)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Generation failed: {error_msg}"
        )

    final_url = result.get("url", "")
    media_id = str(uuid.uuid4())
    logger.info(f"Image generation result - URL present: {bool(final_url)}, URL length: {len(final_url) if final_url else 0}")
    logger.info(f"Full result keys: {result.keys() if result else 'None'}, result: {result}")

    # Apply overlays for images if requested and we have overlay content
    should_apply_image_overlays = (
        request.apply_overlays and
        request.media_type == "image" and
        final_url and
        (request.overlay_text or request.cta_text or request.logo_base64)
    )

    # Apply overlays for videos if requested and we have overlay content
    should_apply_video_overlays = (
        request.apply_overlays and
        request.media_type == "video" and
        final_url and
        (request.overlay_text or request.cta_text or request.logo_base64)
    )

    logger.info(f"")
    logger.info(f"{'='*60}")
    logger.info(f"=== OVERLAY DECISION POINT ===")
    logger.info(f"{'='*60}")
    logger.info(f"Conditions for video overlay:")
    logger.info(f"  1. apply_overlays = {request.apply_overlays}")
    logger.info(f"  2. media_type == 'video' = {request.media_type == 'video'}")
    logger.info(f"  3. final_url exists = {bool(final_url)}")
    logger.info(f"  4. has content (text/cta/logo) = {bool(request.overlay_text or request.cta_text or request.logo_base64)}")
    logger.info(f"     - overlay_text: {bool(request.overlay_text)}")
    logger.info(f"     - cta_text: {bool(request.cta_text)}")
    logger.info(f"     - logo_base64: {bool(request.logo_base64)} (len={len(request.logo_base64) if request.logo_base64 else 0})")
    logger.info(f"")
    logger.info(f">>> RESULT: should_apply_video_overlays = {should_apply_video_overlays} <<<")
    logger.info(f"{'='*60}")

    if should_apply_image_overlays:
        try:
            from app.services.image_compositor import image_compositor

            # Get text overlay settings with defaults
            text_position = "bottom"
            text_alignment = "center"
            primary_color = "#06b6d4"
            accent_color = "#22d3ee"
            headline_color = None  # None = auto-detect based on background
            cta_text_color = "#FFFFFF"
            # Font options - large defaults for mobile-first Meta ads
            headline_font_size = 100
            cta_font_size = 60
            font_family = "default"
            # New text styling options
            text_shadow = True
            text_outline = False
            text_outline_color = "#000000"
            # CTA button styling
            cta_bg_color = "#06b6d4"
            cta_padding = 20

            if request.text_overlay_settings:
                text_position = request.text_overlay_settings.position
                text_alignment = request.text_overlay_settings.alignment
                headline_color = request.text_overlay_settings.headline_color
                cta_text_color = request.text_overlay_settings.cta_text_color or "#FFFFFF"
                # Extract new font options
                headline_font_size = request.text_overlay_settings.headline_font_size
                cta_font_size = request.text_overlay_settings.cta_font_size
                font_family = request.text_overlay_settings.font_family
                # Extract new text styling options
                text_shadow = request.text_overlay_settings.text_shadow
                text_outline = request.text_overlay_settings.text_outline
                text_outline_color = request.text_overlay_settings.text_outline_color
                # Extract CTA button styling
                cta_bg_color = request.text_overlay_settings.cta_bg_color
                cta_padding = request.text_overlay_settings.cta_padding

            if request.color_palette:
                primary_color = request.color_palette.primary
                accent_color = request.color_palette.accent

            # Get logo settings with defaults
            logo_position = "top-right"
            logo_max_height = 120

            if request.logo_settings:
                logo_position = request.logo_settings.position
                logo_max_height = request.logo_settings.max_height

            # Composite the image with overlays
            logger.info(f"Applying overlays: headline={request.overlay_text}, cta={request.cta_text}, has_logo={bool(request.logo_base64)}, headline_color={headline_color}, cta_text_color={cta_text_color}")
            logger.info(f"Font settings: family={font_family}, headline_size={headline_font_size}, cta_size={cta_font_size}, shadow={text_shadow}, outline={text_outline}")
            logger.info(f"Logo settings: position={logo_position}, max_height={logo_max_height}")
            composited_image = await image_compositor.composite_image(
                image_url=final_url,
                headline_text=request.overlay_text,
                cta_text=request.cta_text,
                logo_base64=request.logo_base64,
                text_position=text_position,
                text_alignment=text_alignment,
                primary_color=primary_color,
                accent_color=accent_color,
                headline_color=headline_color,
                cta_text_color=cta_text_color,
                # New font options
                headline_font_size=headline_font_size,
                cta_font_size=cta_font_size,
                font_family=font_family,
                # New text styling options
                text_shadow=text_shadow,
                text_outline=text_outline,
                text_outline_color=text_outline_color,
                # CTA button styling
                cta_bg_color=cta_bg_color,
                cta_padding=cta_padding,
                # New logo positioning
                logo_position=logo_position,
                logo_max_height=logo_max_height,
            )

            # Convert to base64 data URL for the response
            image_base64 = base64.b64encode(composited_image).decode('utf-8')
            final_url = f"data:image/png;base64,{image_base64}"
            logger.info("Successfully applied overlays to generated image")

        except Exception as e:
            logger.error(f"Failed to apply image overlays: {e}")
            # Fall back to original URL without overlays

    # Apply overlays for videos using FFmpeg
    if should_apply_video_overlays:
        try:
            from app.services.video_compositor import video_compositor

            if not video_compositor.is_available():
                logger.warning("FFmpeg not available - skipping video overlays")
            else:
                # Update job status
                JobStatusService.update_status(
                    job_id,
                    JobStatus.COMPOSITING,
                    current_step="Adding text and logo overlays to video...",
                    progress_percent=85,
                )

                # Get text overlay settings with defaults
                text_position = "bottom"
                text_alignment = "center"
                headline_color = "#FFFFFF"
                cta_text_color = "#FFFFFF"
                headline_font_size = 48
                cta_font_size = 32
                font_family = "default"
                text_shadow = True
                text_outline = False
                text_outline_color = "#000000"
                cta_bg_color = "#06b6d4"
                logo_position = "top-right"
                logo_max_height = 80
                logo_scale = 0.15
                logo_opacity = 1.0

                if request.text_overlay_settings:
                    text_position = request.text_overlay_settings.position
                    text_alignment = request.text_overlay_settings.alignment
                    headline_color = request.text_overlay_settings.headline_color or "#FFFFFF"
                    cta_text_color = request.text_overlay_settings.cta_text_color or "#FFFFFF"
                    headline_font_size = min(request.text_overlay_settings.headline_font_size, 72)  # Cap for video
                    cta_font_size = min(request.text_overlay_settings.cta_font_size, 48)
                    font_family = request.text_overlay_settings.font_family
                    text_shadow = request.text_overlay_settings.text_shadow
                    text_outline = request.text_overlay_settings.text_outline
                    text_outline_color = request.text_overlay_settings.text_outline_color
                    cta_bg_color = request.text_overlay_settings.cta_bg_color

                if request.logo_settings:
                    logo_position = request.logo_settings.position
                    logo_max_height = min(request.logo_settings.max_height, 100)  # Cap for video
                    logo_scale = request.logo_settings.scale or 0.15
                    logo_opacity = request.logo_settings.opacity or 1.0

                logger.info(f"")
                logger.info(f">>> CALLING VIDEO COMPOSITOR <<<")
                logger.info(f"    video_url (input): {final_url}")
                logger.info(f"    logo_base64 length: {len(request.logo_base64) if request.logo_base64 else 0}")
                logger.info(f"    logo_position: {logo_position}, logo_scale: {logo_scale}, logo_opacity: {logo_opacity}")

                composited_video_path = await video_compositor.composite_video(
                    video_url=final_url,
                    headline_text=request.overlay_text,
                    cta_text=request.cta_text,
                    logo_base64=request.logo_base64,
                    text_position=text_position,
                    text_alignment=text_alignment,
                    headline_color=headline_color,
                    cta_text_color=cta_text_color,
                    headline_font_size=headline_font_size,
                    cta_font_size=cta_font_size,
                    font_family=font_family,
                    text_shadow=text_shadow,
                    text_outline=text_outline,
                    text_outline_color=text_outline_color,
                    cta_bg_color=cta_bg_color,
                    logo_position=logo_position,
                    logo_max_height=logo_max_height,
                    logo_scale=logo_scale,
                    logo_opacity=logo_opacity,
                )

                logger.info(f">>> COMPOSITOR RETURNED: {composited_video_path} <<<")
                if composited_video_path:
                    # Update final_url to point to the composited video file
                    # We'll serve this via the media file endpoint
                    final_url = composited_video_path
                    logger.info(f"SUCCESS! Video with logo saved to: {composited_video_path}")
                else:
                    logger.error("FAILED! Video compositing returned None - using original video WITHOUT logo")

        except Exception as e:
            logger.error(f"Failed to apply video overlays: {e}")
            # Fall back to original URL without overlays

    # Download and save media to local storage
    JobStatusService.update_status(
        job_id,
        JobStatus.DOWNLOADING,
        current_step="Downloading media file...",
        progress_percent=90,
    )

    local_path = final_url
    file_size = None
    original_url = result.get("url", "")  # Keep original URL for metadata
    logger.info(f"Processing media storage: final_url={final_url}, is_file={os.path.isfile(final_url) if final_url else False}")
    try:
        # Handle local video files (from Veo base64 or FFmpeg compositing)
        if final_url and os.path.isfile(final_url):
            ensure_storage_directory()
            # Copy local file to storage directory (copy instead of move for cross-filesystem support)
            ext = ".mp4" if request.media_type == "video" else ".png"
            dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
            import shutil
            logger.info(f"Copying {final_url} to {dest_path}")
            shutil.copy2(final_url, dest_path)  # copy2 preserves metadata
            # Clean up original temp file
            try:
                os.remove(final_url)
            except Exception:
                pass  # Temp file cleanup is non-critical
            file_size = os.path.getsize(dest_path)
            local_path = dest_path
            logger.info(f"Moved composited video to storage: {dest_path} ({file_size} bytes)")

            # Save metadata to database
            try:
                save_media_metadata(
                    db=db,
                    media_id=media_id,
                    media_type=request.media_type,
                    filename=os.path.basename(dest_path),
                    local_path=dest_path,
                    external_url=original_url,
                    prompt=enhanced_prompt,
                    original_prompt=request.prompt,
                    file_size_bytes=file_size,
                    style_preset=request.style_preset,
                    mood_tone=request.mood_tone,
                    video_length=request.video_length if request.media_type == "video" else None,
                )
                local_path = get_local_media_url(media_id)
            except Exception as e:
                logger.error(f"Failed to save media metadata: {e}")

        # Download from URL (not a base64 data URL or local file)
        elif final_url and final_url.startswith("http"):
            ensure_storage_directory()
            local_path, file_size = await download_media(final_url, media_id, request.media_type)

            # Save metadata to database (using injected session)
            try:
                save_media_metadata(
                    db=db,
                    media_id=media_id,
                    media_type=request.media_type,
                    filename=os.path.basename(local_path),
                    local_path=local_path,
                    external_url=final_url,
                    prompt=enhanced_prompt,
                    original_prompt=request.prompt,
                    file_size_bytes=file_size,
                    style_preset=request.style_preset,
                    mood_tone=request.mood_tone,
                    video_length=request.video_length if request.media_type == "video" else None,
                )
                # Return local path instead of external URL
                local_path = get_local_media_url(media_id)
            except Exception as e:
                logger.error(f"Failed to save media metadata: {e}")
                # Metadata save is non-critical, continue with response
        elif final_url and final_url.startswith("data:image"):
            # For overlaid images (base64), don't save to disk, just return the data URL
            logger.info("Using in-memory base64 image (overlaid)")

    except Exception as e:
        logger.error(f"Failed to save media to local storage: {e}")
        # Fall back to external URL if storage fails
        if final_url:
            logger.warning(f"Falling back to external URL: {final_url[:80]}...")
            local_path = final_url

    # Mark job as completed
    JobStatusService.complete_job(
        job_id,
        media_url=local_path,
        file_size_bytes=file_size,
    )

    # Create response - prefer local path, fallback to OpenAI URL
    response_url = local_path if local_path else final_url
    if not response_url:
        logger.warning(f"Warning: No URL available for media {media_id}")
        response_url = ""

    return GeneratedMedia(
        id=media_id,
        type=request.media_type,
        url=response_url,
        prompt=enhanced_prompt,
        status="complete",
        created_at=datetime.utcnow().isoformat(),
        job_id=job_id,  # Return job_id so frontend can track real-time updates
    )


@router.post("/chat", response_model=MediaChatResponse)
async def chat_with_assistant(
    request: MediaChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION))
):
    """
    Chat with the creative assistant for guided media generation.

    The assistant uses AI-learned visual patterns from top-performing ads
    to automatically generate high-quality creatives.
    """
    logger.info(f"Media chat request: {request.message[:50]}...")

    # Build dynamic system prompt with learned visual patterns
    system_prompt = build_creative_assistant_prompt(request.account_id)

    # Add logo context to help Claude know if logo is provided
    user_message = request.message
    if request.logo_base64:
        user_message = f"{request.message}\n\n[User has provided a logo to include in the ad]"

    # Build conversation for Claude
    messages = []
    for msg in request.conversation_history:
        messages.append({
            "role": msg.role,
            "content": msg.content
        })
    messages.append({
        "role": "user",
        "content": user_message
    })

    try:
        # Get response from Claude with learned patterns
        response = anthropic_client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=system_prompt,
            messages=messages
        )

        assistant_message = response.content[0].text

        # Check if Claude wants to generate media
        generated_media = None
        suggested_settings = None

        if "```json" in assistant_message:
            import json
            import re

            # Extract JSON block
            json_match = re.search(r'```json\s*(.*?)\s*```', assistant_message, re.DOTALL)
            if json_match:
                try:
                    generation_request = json.loads(json_match.group(1))

                    if generation_request.get("generate"):
                        # Trigger actual generation with visual patterns
                        media_type = generation_request.get("media_type", "image")
                        base_prompt = generation_request.get("sora_prompt", request.message)
                        video_length = generation_request.get("video_length", 15)
                        image_size = generation_request.get("image_size", "1024x1024")

                        # Enhance prompt with learned visual patterns
                        try:
                            enhanced_prompt, patterns_used = visual_patterns_service.enhance_prompt_with_patterns(
                                base_prompt,
                                account_id=request.account_id
                            )
                            logger.info(f"Chat generation: Applied visual patterns from learning")
                        except Exception as e:
                            logger.warning(f"Chat: Visual patterns failed, using base prompt: {e}")
                            enhanced_prompt = base_prompt

                        # Generate the image/video
                        result = await generate_media_with_ai(
                            enhanced_prompt,
                            media_type,
                            video_length if media_type == "video" else None,
                            image_size=image_size,
                            include_audio=False  # Default to no audio in chat mode
                        )

                        final_url = result.get("url", "")

                        # Apply overlays if we have logo, headline, or CTA
                        headline = generation_request.get("overlay_text")
                        cta = generation_request.get("cta_text")
                        has_overlays = request.logo_base64 or headline or cta

                        if has_overlays and media_type == "image" and final_url:
                            try:
                                from app.services.image_compositor import ImageCompositor
                                compositor = ImageCompositor()

                                logger.info(f"Chat: Applying overlays - headline='{headline}', cta='{cta}', has_logo={bool(request.logo_base64)}")

                                # Composite with logo, headline, and CTA
                                # Use large fonts for mobile-first Meta ads
                                composited_bytes = await compositor.composite_image(
                                    image_url=final_url,
                                    headline_text=headline,
                                    cta_text=cta,
                                    logo_base64=request.logo_base64,
                                    text_position="bottom",
                                    text_alignment="center",
                                    logo_position="top-right",
                                    logo_max_height=120,
                                    headline_font_size=100,
                                    cta_font_size=60,
                                    text_shadow=True
                                )

                                # Convert bytes to base64 data URL
                                if composited_bytes:
                                    image_base64 = base64.b64encode(composited_bytes).decode('utf-8')
                                    final_url = f"data:image/png;base64,{image_base64}"
                                    logger.info("Chat: Successfully applied overlays to generated image")
                            except Exception as e:
                                logger.warning(f"Chat: Overlay application failed: {e}", exc_info=True)

                        media_id = str(uuid.uuid4())
                        generated_media = GeneratedMedia(
                            id=media_id,
                            type=media_type,
                            url=final_url,
                            prompt=enhanced_prompt,
                            status="complete" if final_url else "pending",
                            created_at=datetime.utcnow().isoformat()
                        )

                        suggested_settings = {
                            "media_type": media_type,
                            "video_length": video_length,
                            "overlay_text": generation_request.get("overlay_text"),
                            "cta_text": generation_request.get("cta_text"),
                            "primary_text": generation_request.get("primary_text"),
                            "style_preset": generation_request.get("style_preset"),
                            "mood_tone": generation_request.get("mood_tone"),
                            "image_size": generation_request.get("image_size"),
                            "placement": generation_request.get("placement")
                        }

                        # Save generated media to database
                        try:
                            local_path = None
                            file_size = 0

                            # Handle local video files (from Veo base64)
                            if final_url and os.path.isfile(final_url):
                                ensure_storage_directory()
                                ext = ".mp4" if media_type == "video" else ".png"
                                dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
                                import shutil
                                shutil.copy2(final_url, dest_path)
                                try:
                                    os.remove(final_url)
                                except Exception:
                                    pass
                                file_size = os.path.getsize(dest_path)
                                local_path = dest_path
                                logger.info(f"Chat: Saved local file to storage: {dest_path}")

                            # Handle HTTP URLs (download)
                            elif final_url and final_url.startswith("http"):
                                ensure_storage_directory()
                                local_path, file_size = await download_media(final_url, media_id, media_type)
                                logger.info(f"Chat: Downloaded media to: {local_path}")

                            # Handle base64 data URLs (images with overlays)
                            elif final_url and final_url.startswith("data:"):
                                ensure_storage_directory()
                                # Extract base64 data
                                base64_data = final_url.split(",")[1] if "," in final_url else final_url
                                image_bytes = base64.b64decode(base64_data)
                                ext = ".png"
                                dest_path = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}{ext}")
                                with open(dest_path, "wb") as f:
                                    f.write(image_bytes)
                                file_size = len(image_bytes)
                                local_path = dest_path
                                logger.info(f"Chat: Saved base64 image to: {dest_path}")

                            # Save metadata to database
                            if local_path:
                                save_media_metadata(
                                    db=db,
                                    media_id=media_id,
                                    media_type=media_type,
                                    filename=os.path.basename(local_path),
                                    local_path=local_path,
                                    external_url=final_url if final_url.startswith("http") else None,
                                    prompt=enhanced_prompt,
                                    original_prompt=base_prompt,
                                    file_size_bytes=file_size,
                                    style_preset=generation_request.get("style_preset"),
                                    mood_tone=generation_request.get("mood_tone"),
                                    video_length=video_length if media_type == "video" else None,
                                )
                                # Update URL to serve from local storage
                                final_url = get_local_media_url(media_id)
                                generated_media.url = final_url
                                logger.info(f"Chat: Saved media metadata to database: {media_id}")

                        except Exception as e:
                            logger.error(f"Chat: Failed to save media to database: {e}")

                        # Clean the JSON block from the message
                        assistant_message = re.sub(r'```json\s*.*?\s*```', '', assistant_message, flags=re.DOTALL).strip()

                except json.JSONDecodeError:
                    logger.warning("Failed to parse generation JSON from Claude response")

        return MediaChatResponse(
            message=assistant_message,
            generated_media=generated_media,
            suggested_settings=suggested_settings
        )

    except anthropic.APIError as e:
        logger.error(f"Anthropic API error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get response from AI assistant"
        )


@router.get("/status/{generation_id}")
async def get_generation_status(generation_id: str, current_user: User = Depends(get_current_user)):
    """
    Get the status of an async generation request.

    Returns real-time status from Redis job tracking.
    """
    job_status = JobStatusService.get_status(generation_id)

    if not job_status:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job {generation_id} not found or expired"
        )

    return {
        "id": generation_id,
        "status": job_status.get("status", "unknown"),
        "current_step": job_status.get("current_step"),
        "progress_percent": job_status.get("progress_percent", 0),
        "media_type": job_status.get("media_type"),
        "prompt": job_status.get("prompt"),
        "media_url": job_status.get("media_url"),
        "file_size_bytes": job_status.get("file_size_bytes"),
        "error_message": job_status.get("error_message"),
        "created_at": job_status.get("created_at"),
        "updated_at": job_status.get("updated_at"),
        "elapsed_seconds": job_status.get("elapsed_seconds"),
    }


@router.get("/history")
async def get_media_history(limit: int = 20, offset: int = 0, current_user: User = Depends(get_current_user), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Get user's media generation history.
    """
    db = SessionLocal()
    try:
        from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

        media_list = db.query(GeneratedMediaModel).filter(
            GeneratedMediaModel.organization_id == ctx.org_id
        ).order_by(
            GeneratedMediaModel.created_at.desc()
        ).offset(offset).limit(limit).all()

        return [
            {
                "id": m.id,
                "media_type": m.media_type,
                "filename": m.filename,
                "url": f"/media/file/{m.id}",
                "external_url": m.external_url,
                "prompt": m.prompt,
                "style_preset": m.style_preset,
                "mood_tone": m.mood_tone,
                "file_size_bytes": m.file_size_bytes,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "downloaded_at": m.downloaded_at.isoformat() if m.downloaded_at else None
            }
            for m in media_list
        ]
    except Exception as e:
        logger.error(f"Error fetching media history: {e}")
        return []
    finally:
        db.close()


@router.get("/file/{media_id}")
async def serve_media(media_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Serve locally stored media file.

    Args:
        media_id: UUID of the media file
        db: Database session (injected by FastAPI)

    Returns:
        FileResponse: The media file with appropriate content-type
    """
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(
        GeneratedMediaModel.id == media_id,
        GeneratedMediaModel.organization_id == ctx.org_id
    ).first()

    if not media:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Media {media_id} not found"
        )

    if not os.path.exists(media.local_path):
        logger.error(f"Media file not found on disk: {media.local_path}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Media file not found on disk"
        )

    media_type = media.media_type
    if media_type == "video":
        content_type = "video/mp4"
    elif media_type == "audio":
        content_type = "audio/mpeg"
    else:
        content_type = "image/png"

    logger.info(f"Serving {media_type} file: {media.local_path}")

    return FileResponse(
        path=media.local_path,
        media_type=content_type,
        filename=media.filename
    )


@router.delete("/{media_id}")
async def delete_media(media_id: str, current_user: User = Depends(get_current_user), ctx: TenantContext = Depends(get_tenant_context)):
    """
    Delete generated media file and database record.

    Args:
        media_id: UUID of the media to delete

    Returns:
        dict: Confirmation of deletion
    """
    db = SessionLocal()
    try:
        from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

        media = db.query(GeneratedMediaModel).filter(
            GeneratedMediaModel.id == media_id,
            GeneratedMediaModel.organization_id == ctx.org_id,
        ).first()

        if not media:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Media {media_id} not found"
            )

        # Delete file from disk
        file_deleted = delete_media_file(media.local_path)

        # Delete record from database
        db.delete(media)
        db.commit()

        logger.info(f"✅ Deleted media {media_id} (file_deleted={file_deleted})")

        return {
            "status": "deleted",
            "id": media_id,
            "file_deleted": file_deleted
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting media {media_id}: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error deleting media"
        )
    finally:
        db.close()


class VideoEditRequest(BaseModel):
    """Request model for video editing"""
    media_id: str = Field(..., description="ID of the media to edit")
    media_url: str = Field(..., description="URL of the video to edit")
    trim_start: Optional[float] = Field(None, ge=0, description="Trim start time in seconds")
    trim_end: Optional[float] = Field(None, ge=0, description="Trim end time in seconds")
    logo_base64: Optional[str] = Field(None, description="Base64-encoded logo image")
    logo_position: Optional[str] = Field("bottom-right", description="Logo position")
    logo_scale: Optional[float] = Field(0.15, ge=0.05, le=0.5, description="Logo scale (0.05-0.5)")
    logo_opacity: Optional[float] = Field(1.0, ge=0.2, le=1.0, description="Logo opacity (0.2-1.0)")


@router.post("/edit-video")
async def edit_video(
    request: VideoEditRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.VIDEO_GENERATION))
):
    """
    Edit a video with trimming and logo overlay.

    Supports:
    - Trimming video to a specific segment
    - Adding logo overlay with custom position, scale, and opacity
    """
    from app.services.video_compositor import video_compositor
    import shutil

    if not video_compositor.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FFmpeg not available for video editing"
        )

    logger.info(f"Video edit request: media_id={request.media_id}, trim={request.trim_start}-{request.trim_end}")

    try:
        # Resolve the video path
        video_path = request.media_url

        # If it's a relative URL, resolve to local path
        if video_path.startswith("/media/file/"):
            media_id = video_path.split("/")[-1]
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media = db.query(GeneratedMediaModel).filter(
                GeneratedMediaModel.id == media_id
            ).first()
            if media:
                video_path = media.local_path

        if not os.path.exists(video_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Video file not found"
            )

        current_path = video_path
        edited_path = None

        # Step 1: Trim video if requested
        if request.trim_start is not None or request.trim_end is not None:
            trimmed_path = await video_compositor.trim_video(
                video_path=current_path,
                start_seconds=request.trim_start or 0,
                end_seconds=request.trim_end
            )
            if trimmed_path:
                current_path = trimmed_path
                edited_path = trimmed_path
                logger.info(f"Video trimmed: {trimmed_path}")

        # Step 2: Add logo if provided
        if request.logo_base64:
            logo_path = await video_compositor.add_logo_only(
                video_path=current_path,
                logo_base64=request.logo_base64,
                logo_position=request.logo_position or "bottom-right",
                logo_scale=request.logo_scale or 0.15,
                logo_opacity=request.logo_opacity or 1.0
            )
            if logo_path:
                # Clean up intermediate file if we trimmed
                if edited_path and edited_path != video_path and os.path.exists(edited_path):
                    try:
                        os.remove(edited_path)
                    except:
                        pass
                current_path = logo_path
                edited_path = logo_path
                logger.info(f"Logo added: {logo_path}")

        if not edited_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No edits were applied"
            )

        # Move to permanent storage
        ensure_storage_directory()
        new_media_id = str(uuid.uuid4())
        final_path = os.path.join(MEDIA_STORAGE_DIR, f"{new_media_id}.mp4")
        shutil.move(edited_path, final_path)

        file_size = os.path.getsize(final_path)
        logger.info(f"Edited video saved: {final_path} ({file_size} bytes)")

        # Save to database
        try:
            from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
            media_record = GeneratedMediaModel(
                id=new_media_id,
                media_type="video",
                filename=os.path.basename(final_path),
                local_path=final_path,
                external_url="",
                prompt=f"Edited from {request.media_id}",
                original_prompt="",
                file_size_bytes=file_size,
            )
            db.add(media_record)
            db.commit()
        except Exception as e:
            logger.warning(f"Failed to save edited media to database: {e}")

        return {
            "id": new_media_id,
            "url": get_local_media_url(new_media_id),
            "status": "complete",
            "message": "Video edited successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Video editing failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Video editing failed: {str(e)}"
        )


# =========================================================================
# FREEPIK AI TOOLS — Editing, Audio, Capabilities
# =========================================================================

@router.get("/capabilities")
async def get_capabilities(current_user: User = Depends(get_current_user)):
    """
    Return all available AI models, editing tools, and audio tools.
    The frontend uses this to populate model pickers and tool panels.
    """
    caps = freepik_ai_service.get_capabilities()
    # Add built-in models
    caps["image_models"]["gpt-image"] = {
        "label": "GPT Image 1.5",
        "description": "OpenAI's latest — fast, high-quality, excellent prompt following",
        "speed": "fast",
        "quality": "high",
        "available": True,
        "default": True,
    }
    caps["video_models"]["veo"] = {
        "label": "Google Veo 3",
        "description": "Google's best — video + synchronized audio, lip-syncing",
        "speed": "medium",
        "quality": "highest",
        "available": google_veo_service.is_available(),
        "default": True,
    }
    return caps


# --- Image editing endpoints ---

class UpscaleRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to upscale (can be /media/file/<id>)")
    scale_factor: Literal["2x", "4x", "8x", "16x"] = Field("2x", description="Upscale multiplier")


@router.post("/edit/upscale")
async def upscale_image(
    request: UpscaleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Upscale an image 2x–16x using Freepik AI Upscaler."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    # Resolve local media paths to absolute file URLs
    image_url = _resolve_media_url(request.image_url, db)

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", f"Upscale {request.scale_factor}")

    try:
        result = await freepik_ai_service.upscale_image(image_url, request.scale_factor, job_id)
        media_id = str(uuid.uuid4())

        # Download and save
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
                            local_path=local_path, external_url=result["url"],
                            prompt=f"Upscaled {request.scale_factor}", original_prompt="",
                            file_size_bytes=file_size)

        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "upscale", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Upscale failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


class RelightRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to relight")
    prompt: str = Field(..., description="Lighting description, e.g. 'warm golden hour sunset lighting'")


@router.post("/edit/relight")
async def relight_image(
    request: RelightRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Change the lighting of an image using a text prompt."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    image_url = _resolve_media_url(request.image_url, db)

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", f"Relight: {request.prompt[:50]}")

    try:
        result = await freepik_ai_service.relight_image(image_url, request.prompt, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
                            local_path=local_path, external_url=result["url"],
                            prompt=f"Relight: {request.prompt}", original_prompt="",
                            file_size_bytes=file_size)

        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "relight", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Relight failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


class StyleTransferRequest(BaseModel):
    image_url: str = Field(..., description="URL of the image to restyle")
    reference_image_url: str = Field(..., description="URL of the style reference image")


@router.post("/edit/style-transfer")
async def style_transfer(
    request: StyleTransferRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Apply the visual style of one image onto another."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    image_url = _resolve_media_url(request.image_url, db)
    ref_url = _resolve_media_url(request.reference_image_url, db)

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "image", "Style transfer")

    try:
        result = await freepik_ai_service.style_transfer(image_url, ref_url, job_id)
        media_id = str(uuid.uuid4())
        local_path, file_size = await download_media(result["url"], media_id, "image")
        save_media_metadata(db=db, media_id=media_id, media_type="image", filename=os.path.basename(local_path),
                            local_path=local_path, external_url=result["url"],
                            prompt="Style transfer", original_prompt="",
                            file_size_bytes=file_size)

        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "style-transfer", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Style transfer failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


# --- Audio generation endpoints ---

class MusicRequest(BaseModel):
    prompt: str = Field(..., description="Music description, e.g. 'uplifting corporate background, hopeful piano'")
    duration_seconds: int = Field(15, ge=5, le=60, description="Duration in seconds (5–60)")


@router.post("/audio/music")
async def generate_music(
    request: MusicRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION)),
):
    """Generate background music from a text description."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "audio", request.prompt[:100])

    try:
        result = await freepik_ai_service.generate_music(request.prompt, request.duration_seconds, job_id)
        media_id = str(uuid.uuid4())

        # Download and persist audio file
        local_path, file_size = await download_media(result["url"], media_id, "audio")
        save_media_metadata(db=db, media_id=media_id, media_type="audio", filename=os.path.basename(local_path),
                            local_path=local_path, external_url=result["url"],
                            prompt=f"Music: {request.prompt}", original_prompt=request.prompt,
                            file_size_bytes=file_size)

        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "music", "duration_seconds": request.duration_seconds, "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Music generation failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


class SoundEffectRequest(BaseModel):
    text: str = Field(..., description="Sound effect description, e.g. 'phone ringing in an office'")
    duration_seconds: float = Field(5.0, ge=1.0, le=30.0, description="Duration in seconds (1–30)")


@router.post("/audio/sound-effect")
async def generate_sound_effect(
    request: SoundEffectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION)),
):
    """Generate a sound effect from a text description."""
    if not freepik_ai_service.is_available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Freepik API not configured")

    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, "audio", request.text[:100])

    try:
        result = await freepik_ai_service.generate_sound_effect(request.text, request.duration_seconds, job_id)
        media_id = str(uuid.uuid4())

        # Download and persist audio file
        local_path, file_size = await download_media(result["url"], media_id, "audio")
        save_media_metadata(db=db, media_id=media_id, media_type="audio", filename=os.path.basename(local_path),
                            local_path=local_path, external_url=result["url"],
                            prompt=f"SFX: {request.text}", original_prompt=request.text,
                            file_size_bytes=file_size)

        JobStatusService.complete_job(job_id, media_url=get_local_media_url(media_id), file_size_bytes=file_size)
        return {"id": media_id, "url": get_local_media_url(media_id), "status": "complete", "tool": "sound-effect", "job_id": job_id}
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        logger.error(f"Sound effect generation failed: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


# --- Helper to resolve /media/file/<id> paths to absolute URLs ---

def _resolve_media_url(url: str, db: Session) -> str:
    """
    If url is a local /media/file/<id> path, resolve it to the file's
    external_url (if available) or raise an error. Freepik needs an HTTP URL.
    """
    if not url.startswith("/media/file/"):
        return url

    media_id = url.split("/")[-1]
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel
    media = db.query(GeneratedMediaModel).filter(GeneratedMediaModel.id == media_id).first()

    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Media {media_id} not found")

    # Prefer external URL (Freepik can't reach localhost)
    if media.external_url and media.external_url.startswith("http"):
        return media.external_url

    # If file exists locally, we'll need to serve it via a publicly accessible URL
    # For now, raise a clear error
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This image is stored locally and has no public URL. "
               "Please use an image URL that starts with http:// or https://"
    )


# =========================================================================
# TOP PERFORMERS — Surface best-graded creatives for "Generate Like This"
# =========================================================================

@router.get("/top-performers/{account_id}")
async def get_top_performers(
    account_id: str,
    min_grade: str = "B",
    limit: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return top-graded ad creatives with S3 image URLs and performance metrics.
    Used by the Media Generator's "Generate More Like This" feature.
    """
    grade_order = {"A": 1, "B": 2, "C": 3, "D": 4, "F": 5}
    if min_grade not in grade_order:
        raise HTTPException(status_code=400, detail=f"Invalid min_grade: {min_grade}")

    query = sa_text("""
        SELECT DISTINCT ON (a.image_hash)
            g.ad_id,
            g.account_id,
            g.overall_grade,
            g.overall_score,
            g.visual_score,
            g.performance_score,
            g.current_cpl,
            g.current_ctr,
            g.current_spend,
            g.current_leads,
            g.current_impressions,
            g.headline_score,
            g.body_score,
            a.image_hash,
            a.video_id,
            a.media_type,
            a.name AS ad_name,
            c.headline,
            c.body,
            c.cta_type,
            f.mood,
            f.has_faces,
            f.image_quality,
            f.has_people,
            f.text_amount,
            f.has_logo,
            f.dominant_colors,
            f.main_subject
        FROM ad_grades g
        JOIN meta_ads_ads a ON g.ad_id = a.ad_id AND g.account_id = a.account_id
        LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id AND a.account_id = c.account_id
        LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
        WHERE g.account_id = :account_id
          AND g.overall_grade <= :min_grade
          AND a.image_hash IS NOT NULL
          AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :account_id)
        ORDER BY a.image_hash, g.overall_score DESC
        LIMIT :limit
    """)

    try:
        rows = db.execute(query, {
            "account_id": account_id,
            "min_grade": min_grade,
            "limit": limit,
        }).fetchall()
    except Exception as e:
        logger.error(f"Top performers query failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to load top performers")

    performers = []
    for row in rows:
        image_hash = row[13]
        video_id = row[14]

        # Get presigned S3 URL
        image_url = None
        if image_hash:
            image_url = get_image_url_cached(account_id, image_hash)
        elif video_id:
            image_url = get_thumbnail_url_cached(account_id, video_id)

        if not image_url:
            continue  # Skip ads with no available image

        dominant_colors = row[26]
        if isinstance(dominant_colors, str):
            import json as _json
            try:
                dominant_colors = _json.loads(dominant_colors)
            except Exception:
                dominant_colors = None

        performers.append({
            "ad_id": row[0],
            "account_id": row[1],
            "grade": row[2],
            "score": round(float(row[3]), 1) if row[3] else None,
            "visual_score": round(float(row[4]), 1) if row[4] else None,
            "performance_score": round(float(row[5]), 1) if row[5] else None,
            "cpl": round(float(row[6]), 2) if row[6] else None,
            "ctr": round(float(row[7]) * 100, 2) if row[7] else None,
            "spend": round(float(row[8]), 2) if row[8] else None,
            "leads": int(row[9]) if row[9] else 0,
            "impressions": int(row[10]) if row[10] else 0,
            "headline_score": round(float(row[11]), 1) if row[11] else None,
            "body_score": round(float(row[12]), 1) if row[12] else None,
            "image_hash": image_hash,
            "image_url": image_url,
            "media_type": row[15] or "image",
            "ad_name": row[16],
            "headline": row[17],
            "body": row[18],
            "cta_type": row[19],
            "visual_features": {
                "mood": row[20],
                "has_faces": row[21],
                "image_quality": row[22],
                "has_people": row[23],
                "text_amount": row[24],
                "has_logo": row[25],
                "dominant_colors": dominant_colors,
                "main_subject": row[27],
            },
        })

    # Sort by score descending (DISTINCT ON may not preserve order)
    performers.sort(key=lambda p: p["score"] or 0, reverse=True)

    return {"performers": performers, "count": len(performers), "account_id": account_id}


class GenerateLikeRequest(BaseModel):
    """Generate a new creative inspired by a top-performing ad."""
    account_id: str = Field(..., description="Meta ad account ID")
    ad_id: str = Field(..., description="Ad ID of the top performer to base generation on")
    mode: Literal["inspired", "style_transfer"] = Field(
        "inspired",
        description="'inspired' = AI-enhanced prompt from winner's patterns. "
                    "'style_transfer' = generate new image then apply winner's visual style."
    )
    prompt: Optional[str] = Field(
        None,
        description="Optional prompt override. If omitted, auto-generates from the winning ad's copy + patterns."
    )
    media_type: str = Field("image", description="'image' or 'video'")
    model: Optional[str] = Field(None, description="AI model override (same as /generate)")


@router.post("/generate-like")
async def generate_like(
    request: GenerateLikeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """
    Generate a new creative inspired by a top-performing ad.

    Two modes:
      - 'inspired': Builds a rich prompt from the winner's visual features, copy,
        and performance patterns, then generates a fresh creative.
      - 'style_transfer': Generates a new image first, then applies the winner's
        visual style using Freepik style transfer.
    """
    # --- Fetch the source ad's data ---
    source_query = sa_text("""
        SELECT
            a.image_hash, a.video_id, a.media_type, a.name,
            c.headline, c.body, c.cta_type,
            g.overall_grade, g.overall_score, g.current_cpl, g.current_ctr,
            f.mood, f.has_faces, f.image_quality, f.has_people,
            f.main_subject, f.scene_type, f.dominant_colors, f.text_amount
        FROM meta_ads_ads a
        LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id AND a.account_id = c.account_id
        LEFT JOIN ad_grades g ON a.ad_id = g.ad_id AND a.account_id = g.account_id
            AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :account_id)
        LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
        WHERE a.ad_id = :ad_id AND a.account_id = :account_id
        LIMIT 1
    """)

    row = db.execute(source_query, {
        "ad_id": request.ad_id,
        "account_id": request.account_id,
    }).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"Ad {request.ad_id} not found in account {request.account_id}")

    source_image_hash = row[0]
    source_headline = row[4] or ""
    source_body = row[5] or ""
    source_cta = row[6] or ""
    source_grade = row[7] or "?"
    source_mood = row[11] or "warm"
    source_has_faces = row[12]
    source_quality = row[13] or "professional"
    source_has_people = row[14]
    source_subject = row[15] or ""
    source_scene = row[16] or ""

    # Get the source image S3 URL (needed for style_transfer mode)
    source_image_url = None
    if source_image_hash:
        source_image_url = get_image_url_cached(request.account_id, source_image_hash)

    # --- Build the generation prompt ---
    if request.prompt:
        base_prompt = request.prompt
    else:
        # Auto-generate from the winning ad's attributes
        parts = []
        if source_subject:
            parts.append(f"A {source_quality} quality {source_subject}")
        else:
            parts.append(f"A {source_quality} quality marketing image")
        if source_scene:
            parts.append(f"in a {source_scene} setting")
        if source_mood:
            parts.append(f"with a {source_mood} mood")
        if source_has_faces or source_has_people:
            parts.append("featuring a relatable person")
        if source_headline:
            parts.append(f'for an ad about "{source_headline}"')
        base_prompt = ", ".join(parts) + ". Behavioral health facility marketing creative."

    # Enhance with account-level winning patterns
    enhanced_prompt, recs = visual_patterns_service.enhance_prompt_with_patterns(
        base_prompt, request.account_id
    )

    # Further enhance with Claude
    job_id = str(uuid.uuid4())
    JobStatusService.create_job(job_id, request.media_type, f"Generating like {source_grade}-grade ad")

    try:
        enhanced_prompt = await enhance_prompt_with_claude(
            enhanced_prompt,
            request.media_type,
            style_preset=recs.get("style_preset", "cinematic"),
            mood_tone=recs.get("mood_tone", "hopeful"),
        )
    except Exception as e:
        logger.warning(f"Claude prompt enhancement failed, using base: {e}")

    # Truncate for API limits
    if len(enhanced_prompt) > 1000:
        enhanced_prompt = enhanced_prompt[:1000]

    # --- Generate ---
    try:
        result = await generate_media_with_ai(
            enhanced_prompt,
            request.media_type,
            job_id=job_id,
            image_size="1024x1024",
            model=request.model,
        )
    except Exception as e:
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

    media_url = result.get("url", "")
    media_id = str(uuid.uuid4())

    # --- Style transfer mode: apply winner's visual style ---
    if request.mode == "style_transfer" and source_image_url and media_url:
        if not freepik_ai_service.is_available():
            logger.warning("Freepik unavailable for style transfer, returning base generation")
        elif media_url.startswith("data:"):
            logger.warning("Style transfer requires HTTP URL, skipping (base64 source)")
        else:
            try:
                JobStatusService.update_status(
                    job_id, JobStatus.GENERATING,
                    current_step="Applying winner's visual style...",
                    progress_percent=80,
                )
                # Save the generated image first so Freepik can access it
                gen_path, gen_size = await download_media(media_url, media_id, request.media_type)
                save_media_metadata(
                    db=db, media_id=media_id, media_type=request.media_type,
                    filename=os.path.basename(gen_path), local_path=gen_path,
                    external_url=media_url if media_url.startswith("http") else None,
                    prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
                    file_size_bytes=gen_size,
                    source_ad_id=request.ad_id,
                )

                # Apply style transfer
                st_result = await freepik_ai_service.style_transfer(
                    media_url if media_url.startswith("http") else source_image_url,
                    source_image_url,
                    job_id=job_id,
                )
                # Replace with style-transferred version
                styled_id = str(uuid.uuid4())
                styled_path, styled_size = await download_media(st_result["url"], styled_id, "image")
                save_media_metadata(
                    db=db, media_id=styled_id, media_type="image",
                    filename=os.path.basename(styled_path), local_path=styled_path,
                    external_url=st_result["url"],
                    prompt=f"Style transfer from {source_grade}-grade ad {request.ad_id}",
                    original_prompt=request.prompt or base_prompt,
                    file_size_bytes=styled_size,
                    source_ad_id=request.ad_id,
                )
                media_id = styled_id
                media_url = get_local_media_url(styled_id)

                JobStatusService.complete_job(job_id, media_url=media_url, file_size_bytes=styled_size)
                return {
                    "id": media_id,
                    "url": media_url,
                    "prompt": enhanced_prompt,
                    "source_ad_id": request.ad_id,
                    "source_grade": source_grade,
                    "mode": "style_transfer",
                    "status": "complete",
                    "job_id": job_id,
                }
            except Exception as e:
                logger.error(f"Style transfer failed, returning base generation: {e}")

    # --- Standard inspired mode (or style transfer fallback) ---
    if media_url.startswith("data:"):
        # Base64 image — save from data URL
        try:
            b64_data = media_url.split(",", 1)[1]
            raw_bytes = base64.b64decode(b64_data)
            ensure_storage_directory()
            ext = ".png" if request.media_type == "image" else ".mp4"
            filename = f"{media_id}{ext}"
            local_path = os.path.join(MEDIA_STORAGE_DIR, filename)
            with open(local_path, "wb") as f:
                f.write(raw_bytes)
            file_size = len(raw_bytes)
        except Exception as e:
            logger.error(f"Failed to save base64 media: {e}")
            JobStatusService.fail_job(job_id, str(e)[:200])
            raise HTTPException(status_code=500, detail="Failed to save generated media")
    else:
        local_path, file_size = await download_media(media_url, media_id, request.media_type)
        filename = os.path.basename(local_path)

    save_media_metadata(
        db=db, media_id=media_id, media_type=request.media_type,
        filename=filename, local_path=local_path,
        external_url=media_url if media_url.startswith("http") else None,
        prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
        file_size_bytes=file_size,
        source_ad_id=request.ad_id,
    )

    final_url = get_local_media_url(media_id)
    JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

    return {
        "id": media_id,
        "url": final_url,
        "prompt": enhanced_prompt,
        "source_ad_id": request.ad_id,
        "source_grade": source_grade,
        "mode": request.mode,
        "status": "complete",
        "job_id": job_id,
    }


# ─── Inspiration Lineage ─────────────────────────────────────────────────────

@router.get("/inspiration-lineage/{media_id}")
async def get_inspiration_lineage(
    media_id: str,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get the source ad metadata for a generated creative."""
    from app.models.sqlalchemy_models import GeneratedMedia as GeneratedMediaModel

    media = db.query(GeneratedMediaModel).filter(GeneratedMediaModel.id == media_id).first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    if not media.source_ad_id:
        return {"has_source": False}

    # Try to fetch source ad grade and features
    source = db.execute(
        sa_text("""
            SELECT g.overall_grade, g.overall_score, g.visual_score, g.performance_score,
                   g.current_cpl, g.current_ctr, g.current_leads,
                   f.mood, f.has_faces, f.image_quality, f.main_subject
            FROM ad_grades g
            LEFT JOIN ml_image_features f ON g.image_hash = f.image_hash AND g.account_id = f.account_id
            WHERE g.ad_id = :ad_id
            ORDER BY g.grade_date DESC LIMIT 1
        """),
        {"ad_id": media.source_ad_id},
    ).first()

    if not source:
        return {"has_source": True, "source_ad_id": media.source_ad_id, "source_available": False}

    return {
        "has_source": True,
        "source_ad_id": media.source_ad_id,
        "source_available": True,
        "grade": source.overall_grade,
        "score": source.overall_score,
        "visual_score": source.visual_score,
        "performance_score": source.performance_score,
        "cpl": source.current_cpl,
        "ctr": source.current_ctr,
        "leads": source.current_leads,
        "mood": source.mood,
        "has_faces": source.has_faces,
        "image_quality": source.image_quality,
        "main_subject": source.main_subject,
    }


# ─── Blend Mode (merge multiple top performers) ──────────────────────────────


class GenerateBlendRequest(BaseModel):
    """Generate a new creative by blending traits from 2-3 top performers."""
    account_id: str = Field(..., description="Meta ad account ID")
    ad_ids: List[str] = Field(..., min_length=2, max_length=3, description="2-3 ad IDs to blend")
    prompt: Optional[str] = Field(None, description="Optional prompt override")
    media_type: str = Field("image")
    model: Optional[str] = Field(None)


@router.post("/generate-blend")
async def generate_blend(
    request: GenerateBlendRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.IMAGE_GENERATION)),
):
    """Blend visual traits from 2-3 top-performing ads into a new creative."""
    job_id = str(uuid.uuid4())
    media_id = str(uuid.uuid4())

    JobStatusService.create_job(
        job_id, job_type="blend",
        initial_status=JobStatus.STARTING,
        metadata={"ad_ids": request.ad_ids, "account_id": request.account_id},
    )

    # Fetch source ads' visual features and copy
    sources = []
    for ad_id in request.ad_ids:
        row = db.execute(sa_text("""
            SELECT a.ad_id, a.image_hash, a.media_type,
                   c.headline, c.body, c.cta_type,
                   g.overall_grade, g.overall_score, g.current_cpl,
                   f.mood, f.has_faces, f.has_people, f.image_quality,
                   f.main_subject, f.scene_type, f.dominant_colors, f.color_temperature
            FROM meta_ads_ads a
            LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
            LEFT JOIN ad_grades g ON a.ad_id = g.ad_id
                AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades WHERE ad_id = a.ad_id)
            LEFT JOIN ml_image_features f ON a.image_hash = f.image_hash AND a.account_id = f.account_id
            WHERE a.ad_id = :ad_id AND a.account_id = :account_id
            LIMIT 1
        """), {"ad_id": ad_id, "account_id": request.account_id}).first()
        if row:
            sources.append(row)

    if len(sources) < 2:
        JobStatusService.fail_job(job_id, "Could not find enough source ads")
        raise HTTPException(status_code=404, detail="Could not find enough source ads to blend")

    # --- Blend logic ---
    # Moods: most common, or first if all different
    moods = [s.mood for s in sources if s.mood]
    blended_mood = max(set(moods), key=moods.count) if moods else "hopeful"

    # Subjects: union
    subjects = list({s.main_subject for s in sources if s.main_subject})

    # Faces: include if ANY source has faces
    has_faces = any(s.has_faces for s in sources)
    has_people = any(s.has_people for s in sources)

    # Quality: best quality from sources
    quality_rank = {"professional": 4, "high": 3, "medium": 2, "low": 1}
    best_quality = max(
        (s.image_quality for s in sources if s.image_quality),
        key=lambda q: quality_rank.get(q, 0),
        default="professional"
    )

    # Headline: from highest-scoring source
    best_source = max(sources, key=lambda s: s.overall_score or 0)
    blended_headline = best_source.headline

    # CTA: most common
    ctas = [s.cta_type for s in sources if s.cta_type]
    blended_cta = max(set(ctas), key=ctas.count) if ctas else None

    # Build blended prompt
    if request.prompt:
        base_prompt = request.prompt
    else:
        parts = [f"A {best_quality} quality"]
        if subjects:
            parts.append(" and ".join(subjects[:3]))
        parts.append(f"with a {blended_mood} mood")
        if has_faces or has_people:
            parts.append("featuring a relatable person")
        if blended_headline:
            parts.append(f'for an ad about "{blended_headline}"')
        base_prompt = ", ".join(parts) + ". Behavioral health facility marketing creative."

    # Enhance with account-level patterns
    from app.services.visual_patterns_service import visual_patterns_service
    enhanced_prompt, recs = visual_patterns_service.enhance_prompt_with_patterns(
        base_prompt, request.account_id
    )

    # Further enhance with Claude
    enhanced_prompt = enhance_prompt_with_claude(
        enhanced_prompt,
        request.media_type,
        style_preset=recs.get("style_preset", "cinematic"),
        mood_tone=blended_mood,
    )

    # Truncate for API limits
    if len(enhanced_prompt) > 1000:
        enhanced_prompt = enhanced_prompt[:997] + "..."

    JobStatusService.update_status(
        job_id, JobStatus.GENERATING,
        current_step=f"Generating blended creative from {len(sources)} top ads...",
        progress_percent=50,
    )

    # Generate
    try:
        result = await generate_media_with_ai(
            enhanced_prompt, request.media_type,
            job_id=job_id, model=request.model,
        )
        media_url = result.get("url") or result.get("image_url") or result.get("video_url", "")
    except Exception as e:
        logger.error(f"Blend generation failed: {e}")
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail="Generation failed")

    # Save
    raw_bytes = result.get("raw_bytes")
    if raw_bytes:
        ensure_storage_directory()
        ext = ".png" if request.media_type == "image" else ".mp4"
        filename = f"{media_id}{ext}"
        local_path = os.path.join(MEDIA_STORAGE_DIR, filename)
        with open(local_path, "wb") as f:
            f.write(raw_bytes)
        file_size = len(raw_bytes)
    else:
        local_path, file_size = await download_media(media_url, media_id, request.media_type)
        filename = os.path.basename(local_path)

    save_media_metadata(
        db=db, media_id=media_id, media_type=request.media_type,
        filename=filename, local_path=local_path,
        external_url=media_url if media_url.startswith("http") else None,
        prompt=enhanced_prompt, original_prompt=request.prompt or base_prompt,
        file_size_bytes=file_size,
        source_ad_id=request.ad_ids[0],
    )

    final_url = get_local_media_url(media_id)
    JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

    return {
        "id": media_id,
        "url": final_url,
        "prompt": enhanced_prompt,
        "source_ad_ids": request.ad_ids,
        "blended_traits": {
            "mood": blended_mood,
            "subjects": subjects,
            "has_faces": has_faces,
            "quality": best_quality,
            "headline": blended_headline,
            "cta": blended_cta,
        },
        "mode": "blend",
        "status": "complete",
        "job_id": job_id,
    }


# ─── Image Montage → Video ───────────────────────────────────────────────────


class TextSlide(BaseModel):
    """A text-only slide to insert between images."""
    text: str = Field(..., description="Main text")
    subtitle: Optional[str] = Field(None, description="Smaller subtitle below main text")
    insert_after: int = Field(..., ge=0, description="Insert after this image index (0-based)")
    bg_colors: List[str] = Field(["#0f172a", "#1e293b"], description="Gradient colors [top, bottom]")
    text_color: str = Field("#ffffff")
    font_size: int = Field(64, ge=24, le=120)


class MontageRequest(BaseModel):
    """Request to create a video montage from multiple images."""
    images: List[str] = Field(..., min_length=2, max_length=20, description="Base64-encoded images (PNG/JPG)")
    duration_per_image: float = Field(3.0, ge=1.0, le=10.0, description="Seconds each image is shown")
    transition: str = Field("fade", description="Transition effect between images")
    transition_duration: float = Field(0.5, ge=0.1, le=2.0, description="Transition duration in seconds")
    resolution: str = Field("1080x1920", description="Output resolution WxH (e.g. 1080x1920 portrait, 1920x1080 landscape)")
    ken_burns: bool = Field(True, description="Apply subtle zoom/pan motion to each image")
    # Optional enhancements (set by AI chat)
    text_slides: Optional[List[TextSlide]] = Field(None, description="Text-only slides to insert between images")
    logo_base64: Optional[str] = Field(None, description="Logo image as base64 to overlay on the video")
    logo_position: str = Field("bottom-right", description="Logo position (9-point grid)")
    logo_scale: float = Field(0.12, ge=0.05, le=0.5, description="Logo size as fraction of video width")
    music_prompt: Optional[str] = Field(None, description="Prompt for AI background music generation")

    @field_validator("resolution")
    @classmethod
    def validate_resolution(cls, v: str) -> str:
        if not re.match(r"^\d{3,4}x\d{3,4}$", v):
            raise ValueError("Resolution must be WxH, e.g. 1920x1080")
        w, h = map(int, v.split("x"))
        if w > 3840 or h > 3840:
            raise ValueError("Maximum dimension is 3840")
        return v


@router.post("/montage")
async def create_montage(
    request: MontageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.VIDEO_GENERATION)),
):
    """
    Create a video montage from uploaded images.

    Supports text slides between images, logo overlay, and AI background music.
    """
    from app.services.video_compositor import video_compositor
    import shutil
    import tempfile

    if not video_compositor.is_available():
        raise HTTPException(status_code=503, detail="FFmpeg not available on this server")

    media_id = str(uuid.uuid4())
    job_id = f"montage_{media_id}"
    JobStatusService.create_job(job_id, media_type="video", prompt="Image montage")
    JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Decoding images...", progress_percent=5)

    width, height = map(int, request.resolution.split("x"))
    temp_dir = tempfile.mkdtemp(prefix="montage_imgs_")
    temp_files: list[str] = []  # extra temp files to clean up

    try:
        # 1. Decode user images to temp files
        image_paths: list[str] = []
        for i, b64 in enumerate(request.images):
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64)
            ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".png"
            path = os.path.join(temp_dir, f"img_{i:03d}{ext}")
            with open(path, "wb") as f:
                f.write(raw)
            image_paths.append(path)

        # 2. Generate and insert text slides
        if request.text_slides:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Creating text slides...", progress_percent=15)
            # Sort by insert_after descending so indices don't shift
            for ts in sorted(request.text_slides, key=lambda t: t.insert_after, reverse=True):
                slide_path = video_compositor.generate_text_slide(
                    text=ts.text,
                    width=width, height=height,
                    bg_colors=tuple(ts.bg_colors[:2]) if len(ts.bg_colors) >= 2 else ("#0f172a", "#1e293b"),
                    text_color=ts.text_color,
                    font_size=ts.font_size,
                    subtitle=ts.subtitle,
                )
                temp_files.append(slide_path)
                idx = min(ts.insert_after + 1, len(image_paths))
                image_paths.insert(idx, slide_path)

        if len(image_paths) < 2:
            raise HTTPException(status_code=400, detail="Need at least 2 slides after text insertion")

        # 3. Create montage video
        JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Creating montage video...", progress_percent=25)
        montage_path = await video_compositor.create_montage(
            image_paths=image_paths,
            duration_per_image=request.duration_per_image,
            transition=request.transition,
            transition_duration=request.transition_duration,
            width=width, height=height,
            ken_burns=request.ken_burns,
        )
        if not montage_path:
            JobStatusService.fail_job(job_id, "FFmpeg montage creation failed")
            raise HTTPException(status_code=500, detail="Montage creation failed")
        temp_files.append(montage_path)

        current_video = montage_path

        # 4. Logo overlay
        if request.logo_base64:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Adding logo...", progress_percent=60)
            logo_data = request.logo_base64
            if "," in logo_data:
                logo_data = logo_data.split(",", 1)[1]
            logo_bytes = base64.b64decode(logo_data)
            logo_path = os.path.join(temp_dir, "logo.png")
            with open(logo_path, "wb") as f:
                f.write(logo_bytes)

            logo_video = await video_compositor.add_logo_only(
                video_path=current_video,
                logo_path=logo_path,
                position=request.logo_position,
                scale=request.logo_scale,
                opacity=1.0,
            )
            if logo_video:
                temp_files.append(logo_video)
                current_video = logo_video

        # 5. Background music
        if request.music_prompt:
            JobStatusService.update_status(job_id, JobStatus.GENERATING, current_step="Generating background music...", progress_percent=70)
            try:
                video_dur = await video_compositor.get_video_duration(current_video) or 15
                music_result = await freepik_ai_service.generate_music(
                    prompt=request.music_prompt,
                    duration_seconds=min(int(video_dur) + 2, 30),
                )
                if music_result and music_result.get("url"):
                    # Download music file
                    music_path = os.path.join(temp_dir, "music.mp3")
                    async with httpx.AsyncClient(timeout=60) as client:
                        resp = await client.get(music_result["url"])
                        resp.raise_for_status()
                        with open(music_path, "wb") as f:
                            f.write(resp.content)

                    merged = await video_compositor.merge_audio(current_video, music_path)
                    if merged:
                        temp_files.append(merged)
                        current_video = merged
            except Exception as e:
                logger.warning(f"Music generation failed (non-fatal): {e}")

        # 6. Save final video
        JobStatusService.update_status(job_id, JobStatus.DOWNLOADING, current_step="Saving video...", progress_percent=90)
        ensure_storage_directory()
        dest = os.path.join(MEDIA_STORAGE_DIR, f"{media_id}.mp4")
        shutil.copy2(current_video, dest)
        file_size = os.path.getsize(dest)

        save_media_metadata(
            db=db, media_id=media_id, media_type="video",
            filename=f"{media_id}.mp4", local_path=dest, external_url=None,
            prompt=f"Montage of {len(request.images)} images ({request.transition} transition, {request.duration_per_image}s/slide)",
            original_prompt="Image montage",
            file_size_bytes=file_size,
            video_length=int(len(image_paths) * request.duration_per_image),
        )

        final_url = get_local_media_url(media_id)
        JobStatusService.complete_job(job_id, media_url=final_url, file_size_bytes=file_size)

        return {
            "id": media_id,
            "type": "video",
            "url": final_url,
            "status": "complete",
            "job_id": job_id,
            "duration": round(len(image_paths) * request.duration_per_image - (len(image_paths) - 1) * request.transition_duration, 1),
            "created_at": datetime.utcnow().isoformat(),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Montage endpoint error: {e}")
        JobStatusService.fail_job(job_id, str(e)[:200])
        raise HTTPException(status_code=500, detail=f"Montage creation failed: {str(e)[:200]}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        for f in temp_files:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except Exception:
                pass


# ─── Montage AI Chat ─────────────────────────────────────────────────────────

MONTAGE_SYSTEM_PROMPT = """You are a creative video montage assistant. The user has uploaded images and wants you to help configure their video montage.

You can control these settings:
- duration_per_image: 1-10 seconds (default 3)
- transition: fade, fadeblack, fadewhite, dissolve, wipeleft, wiperight, slideright, slideleft, circlecrop, circleopen, radial, smoothleft, smoothright, zoomin
- transition_duration: 0.1-2 seconds (default 0.5)
- resolution: "1080x1920" (portrait), "1920x1080" (landscape), "1080x1080" (square)
- ken_burns: true/false (subtle zoom/pan motion on each image)
- text_slides: Insert text-only slides between images. Each has: text, subtitle (optional), insert_after (0-based image index), bg_colors ([top, bottom] hex), text_color (hex), font_size (24-120)
- logo_position: top-left, top-center, top-right, middle-left, middle-center, middle-right, bottom-left, bottom-center, bottom-right
- music_prompt: Describe the background music style (e.g. "calm piano, hopeful ambient")

ALWAYS respond with valid JSON in this exact format:
{
  "message": "Your friendly response explaining what you'll do",
  "config": {
    "duration_per_image": 3,
    "transition": "fade",
    "transition_duration": 0.5,
    "resolution": "1080x1920",
    "ken_burns": true
  },
  "text_slides": [],
  "add_logo": false,
  "logo_position": "bottom-right",
  "logo_scale": 0.12,
  "music_prompt": null
}

Rules:
- text_slides is an array. Each element: {"text": "...", "subtitle": "...", "insert_after": 0, "bg_colors": ["#0f172a", "#1e293b"], "text_color": "#ffffff", "font_size": 64}
- insert_after is 0-based. 0 means after the first image, etc.
- add_logo is a boolean — set true if the user wants their logo added (the frontend will provide the actual logo image)
- music_prompt is null if no music, or a descriptive string
- Keep messages concise and enthusiastic
- If the user hasn't specified something, use sensible defaults
- If the user says "add text between every slide" or similar, generate appropriate text_slides for each gap
"""


class MontageChatMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str


class MontageChatRequest(BaseModel):
    message: str = Field(..., description="User's message")
    conversation_history: List[MontageChatMessage] = Field(default_factory=list)
    image_count: int = Field(0, ge=0, description="Number of images the user has uploaded")


@router.post("/montage/chat")
async def montage_chat(
    request: MontageChatRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(10, 60)),
):
    """Chat with AI to configure a montage — returns structured settings."""
    try:
        messages = []
        for msg in request.conversation_history:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append({"role": "user", "content": request.message})

        system = MONTAGE_SYSTEM_PROMPT
        if request.image_count > 0:
            system += f"\n\nThe user has uploaded {request.image_count} images (indices 0 to {request.image_count - 1})."

        response = anthropic_client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            system=system,
            messages=messages,
        )

        raw = response.content[0].text.strip()

        # Parse JSON from response (handle markdown code fences)
        import json as _json
        json_str = raw
        if "```" in json_str:
            json_str = json_str.split("```")[1]
            if json_str.startswith("json"):
                json_str = json_str[4:]
            json_str = json_str.strip()

        parsed = _json.loads(json_str)

        return {
            "message": parsed.get("message", ""),
            "config": parsed.get("config", {}),
            "text_slides": parsed.get("text_slides", []),
            "add_logo": parsed.get("add_logo", False),
            "logo_position": parsed.get("logo_position", "bottom-right"),
            "logo_scale": parsed.get("logo_scale", 0.12),
            "music_prompt": parsed.get("music_prompt"),
        }

    except _json.JSONDecodeError:
        # If Claude didn't return valid JSON, return the raw message
        return {
            "message": raw if 'raw' in dir() else "I had trouble formatting my response. Could you try rephrasing?",
            "config": {},
            "text_slides": [],
            "add_logo": False,
            "logo_position": "bottom-right",
            "logo_scale": 0.12,
            "music_prompt": None,
        }
    except Exception as e:
        logger.error(f"Montage chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Chat failed: {str(e)[:200]}")
