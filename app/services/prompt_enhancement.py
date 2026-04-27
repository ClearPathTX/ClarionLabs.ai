"""
Prompt Enhancement Service

Handles building and enhancing prompts for AI media generation:
- Combining user inputs with style/mood/color settings
- Claude-powered prompt optimization for Sora/DALL-E
- Creative assistant system prompt assembly (chat mode)
"""

from typing import Optional
from loguru import logger
import anthropic
import os

from app.core.config import settings
from app.services.visual_patterns_service import visual_patterns_service
from app.services.prompt_recommendation_service import prompt_recommendation_service
from app.services.copy_learning_service import copy_learning_service

anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


STYLE_PRESET_DESCRIPTIONS = {
    "cinematic": "cinematic film quality, dramatic lighting, shallow depth of field, movie-like composition, anamorphic lens flare",
    "corporate": "clean professional aesthetic, modern minimalist design, corporate branding style, polished and sleek",
    "emotional": "emotionally evocative, heartfelt atmosphere, soft warm lighting, intimate and touching mood",
    "minimal": "minimalist design, simple elegant composition, negative space, clean lines, sophisticated restraint",
    "bold": "vibrant saturated colors, high contrast, dynamic composition, energetic and eye-catching",
    "nature": "organic natural elements, serene outdoor settings, earthy tones, peaceful and grounding atmosphere",
}

MOOD_TONE_DESCRIPTIONS = {
    "hopeful": "optimistic and uplifting mood, golden hour lighting, sense of new beginnings and possibility",
    "urgent": "high energy, dynamic movement, sense of importance and immediacy, bold contrasts",
    "calm": "peaceful and serene atmosphere, soft diffused lighting, tranquil and relaxing mood",
    "professional": "polished and trustworthy feel, confident presentation, business-appropriate aesthetics",
    "warm": "cozy inviting atmosphere, warm color temperature, friendly and approachable feeling",
    "inspiring": "motivational and empowering mood, aspirational imagery, sense of achievement and growth",
}

PLACEMENT_ASPECT_GUIDANCE = {
    "feed": "ASPECT RATIO: 1:1 square (1024x1024). Compose for a centered, balanced layout. Content must work in a square frame — no wide panoramic shots.",
    "stories_reels": "ASPECT RATIO: 9:16 tall vertical (1024x1792). Compose for a full-screen mobile experience — stack elements vertically, use the full height. Subject should be vertically oriented.",
    "right_column": "ASPECT RATIO: 1.91:1 wide horizontal (1792x1024). Compose for a landscape banner — wide establishing shots work well. Keep the subject compact since the ad renders small.",
    "carousel": "ASPECT RATIO: 1:1 square (1024x1024). Compose for a square card in a swipeable carousel — single clear focal point per card, keep visuals simple.",
}

PLACEMENT_SIZE_MAP = {
    "feed": "1024x1024",
    "stories_reels": "1024x1792",
    "right_column": "1792x1024",
    "carousel": "1024x1024",
}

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


def build_enhanced_prompt(
    user_prompt: str,
    media_type: str,
    style_preset: Optional[str] = None,
    mood_tone: Optional[str] = None,
    color_palette=None,
    overlay_text: Optional[str] = None,
    text_overlay_settings=None,
    placement: Optional[str] = None,
    image_size: Optional[str] = None,
) -> str:
    """Build an enhanced prompt incorporating all the creative settings."""
    style_desc = STYLE_PRESET_DESCRIPTIONS.get(style_preset, "") if style_preset else ""
    mood_desc = MOOD_TONE_DESCRIPTIONS.get(mood_tone, "") if mood_tone else ""

    color_instructions = ""
    if color_palette:
        color_instructions = (
            f"Color scheme using {color_palette.primary} as primary, "
            f"{color_palette.secondary} as secondary, and "
            f"{color_palette.accent} as accent colors."
        )

    text_instructions = ""
    if overlay_text and text_overlay_settings:
        text_instructions = f"""
Text overlay specifications:
- Text: "{overlay_text}"
- Position: {text_overlay_settings.position} of frame
- Alignment: {text_overlay_settings.alignment}
- Animation: {text_overlay_settings.animation} effect
"""

    aspect_guidance = ""
    if placement and placement in PLACEMENT_ASPECT_GUIDANCE:
        aspect_guidance = PLACEMENT_ASPECT_GUIDANCE[placement]
    elif image_size:
        size_guidance = {
            "1024x1024": "ASPECT RATIO: 1:1 square. Compose for a centered, balanced layout.",
            "1024x1792": "ASPECT RATIO: 9:16 tall vertical. Compose for full-screen mobile — stack elements vertically.",
            "1792x1024": "ASPECT RATIO: 1.91:1 wide horizontal. Compose for landscape banner format.",
            "1024x1536": "ASPECT RATIO: 2:3 portrait. Compose for a taller-than-wide layout.",
            "1536x1024": "ASPECT RATIO: 3:2 landscape. Compose for a wider-than-tall layout.",
        }
        aspect_guidance = size_guidance.get(image_size, "")

    enhanced_prompt = f"""Create a {media_type} with the following specifications:

{aspect_guidance}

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
    color_palette=None,
    overlay_text: Optional[str] = None,
    text_overlay_settings=None,
    placement: Optional[str] = None,
    image_size: Optional[str] = None,
) -> str:
    """Use Claude to enhance and optimize the user's prompt for Sora/DALL-E generation."""
    base_prompt = build_enhanced_prompt(
        user_prompt, media_type, style_preset, mood_tone,
        color_palette, overlay_text, text_overlay_settings,
        placement, image_size,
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
        # Run blocking Anthropic SDK call in a thread to avoid blocking the
        # async event loop when called from async route handlers.
        response = anthropic_client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": enhancement_prompt}]
        )
        return response.content[0].text.strip()
    except Exception as e:
        logger.error(f"Claude prompt enhancement failed: {e}")
        return base_prompt


def build_creative_assistant_prompt(account_id: str = None) -> str:
    """Build the creative assistant prompt with learned visual patterns and recommended prompts."""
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
