"""
Google Ads API Routes

FastAPI endpoints for AI-powered Google Ads content generation.
Generates landing pages, ad descriptions, and sitelinks for treatment facilities.
"""

from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel, Field, validator
from typing import List, Optional, Dict
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import get_current_user
from app.core.config import settings
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from loguru import logger
import anthropic
import os
import requests
from bs4 import BeautifulSoup

router = APIRouter(prefix="/googleads", tags=["GoogleAds"])


def score_keyword_relevance(keywords: List[str], text: str) -> Dict:
    """
    Score how well a piece of ad copy incorporates target keywords.

    Returns:
        score: float 0.0–1.0 (fraction of keywords matched)
        matched_keywords: list of keywords found in the text
        coverage_pct: score as a percentage
    """
    if not keywords:
        return {"score": 1.0, "matched_keywords": [], "coverage_pct": 100.0}

    text_lower = text.lower()
    matched = [kw for kw in keywords if kw.lower() in text_lower]
    score = len(matched) / len(keywords)

    return {
        "score": round(score, 2),
        "matched_keywords": matched,
        "coverage_pct": round(score * 100, 1),
    }


def fetch_url_content(url: str, max_length: int = 8000) -> Dict[str, str]:
    """
    Fetch and extract text content from a URL.

    Args:
        url: The URL to fetch
        max_length: Maximum length of extracted text

    Returns:
        Dictionary with 'url', 'title', and 'content' keys
    """
    try:
        logger.info(f"Fetching content from: {url}")

        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'html.parser')

        # Remove unwanted elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()

        title = soup.title.string if soup.title else "No title"
        text = soup.get_text(separator=' ', strip=True)

        # Clean up whitespace
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        text = ' '.join(chunk for chunk in chunks if chunk)

        if len(text) > max_length:
            text = text[:max_length] + "..."

        logger.info(f"Successfully fetched {len(text)} characters from {url}")

        return {
            'url': url,
            'title': title,
            'content': text
        }

    except Exception as e:
        logger.error(f"Error fetching {url}: {str(e)}")
        return {'url': url, 'title': 'Error', 'content': f'Could not fetch content: {str(e)}'}


# ============================================================================
# Landing Page Generation
# ============================================================================

class LandingPageRequest(BaseModel):
    """Request model for landing page generation"""
    facilityName: str = Field(..., description="Name of the treatment facility")
    facilityWebsite: str = Field(..., description="Facility website URL")
    referenceUrl: str = Field(..., description="URL of reference landing page to match style")
    keywords: List[str] = Field(..., description="List of keywords for the new landing page")
    targetAudience: Optional[str] = Field(None, description="Target audience description")


class LandingPageResponse(BaseModel):
    """Response model for generated landing page"""
    content: str = Field(..., description="Generated landing page content in HTML/markdown")
    headline: str = Field(..., description="Main headline for the landing page")
    metadata: dict = Field(default_factory=dict, description="Additional metadata")


@router.post("/generate-landing-page", response_model=LandingPageResponse)
async def generate_landing_page(
    request: LandingPageRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate a landing page based on a reference URL and new keywords.

    This endpoint:
    1. Fetches the reference landing page to understand the style/structure
    2. Uses Claude to generate a new landing page matching that style
    3. Incorporates the provided keywords naturally
    4. Returns formatted landing page content
    """
    try:
        logger.info(f"Generating landing page for {request.facilityName} with keywords: {', '.join(request.keywords[:3])}...")

        # Fetch reference page content
        reference_content = fetch_url_content(request.referenceUrl)

        # Get Claude API key
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        client = anthropic.Anthropic(api_key=api_key)

        # Construct prompt
        keywords_text = ", ".join(request.keywords)

        prompt = f"""I am creating a new landing page for "{request.facilityName}" - a drug and alcohol treatment center.

**Task:** Create a landing page using the style and structure of the reference page below, but focused on these new keywords: {keywords_text}

**Reference Landing Page:**
URL: {reference_content['url']}
Title: {reference_content['title']}
Content: {reference_content['content']}

**New Landing Page Requirements:**
- Facility: {request.facilityName}
- Website: {request.facilityWebsite}
- Keywords to incorporate: {keywords_text}
"""

        if request.targetAudience:
            prompt += f"- Target Audience: {request.targetAudience}\n"

        prompt += """
**Instructions:**
1. Study the reference page structure, tone, and formatting
2. Create a new landing page that matches this style but focuses on the new keywords
3. Include:
   - Compelling headline (H1)
   - Subheadings (H2, H3)
   - Body content with natural keyword integration
   - Call-to-action sections
   - Trust-building elements (credentials, testimonials framework)
   - Contact information section
4. Use HTML formatting with semantic tags
5. Make it conversion-optimized and SEO-friendly
6. Natural, human-written tone that doesn't sound AI-generated

Return the complete landing page content in clean HTML format."""

        # Generate landing page
        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=8000,
            temperature=0.7,
            messages=[{"role": "user", "content": prompt}]
        )

        content = message.content[0].text

        # Extract headline (look for first H1 tag)
        headline = ""
        if "<h1>" in content.lower():
            start = content.lower().find("<h1>") + 4
            end = content.lower().find("</h1>", start)
            if end > start:
                headline = content[start:end].strip()

        if not headline:
            headline = f"{request.facilityName} - {request.keywords[0] if request.keywords else 'Treatment Services'}"

        logger.info(f"Landing page generated successfully")

        return LandingPageResponse(
            content=content,
            headline=headline,
            metadata={
                "facility": request.facilityName,
                "keywords": request.keywords,
                "referenceUrl": request.referenceUrl,
                "model": settings.ANTHROPIC_MODEL
            }
        )

    except Exception as e:
        logger.error(f"Error generating landing page: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate landing page: {str(e)}"
        )


# ============================================================================
# Ad Headlines Generation
# ============================================================================

class AdHeadline(BaseModel):
    """Model for a single ad headline"""
    text: str = Field(..., description="Ad headline text")
    charCount: int = Field(..., description="Character count including spaces")
    relevanceScore: float = Field(0.0, description="Keyword relevance score (0.0–1.0)")
    matchedKeywords: List[str] = Field(default_factory=list, description="Keywords found in this headline")


class AdHeadlinesRequest(BaseModel):
    """Request model for ad headlines generation"""
    facilityName: str = Field(..., description="Name of the treatment facility")
    facilityWebsite: str = Field(..., description="Facility website URL for inspiration")
    keywords: List[str] = Field(default_factory=list, description="Keywords to incorporate")
    count: int = Field(15, ge=1, le=20, description="Number of headlines to generate")


class AdHeadlinesResponse(BaseModel):
    """Response model for generated ad headlines"""
    headlines: List[AdHeadline] = Field(..., description="List of generated headlines")
    metadata: dict = Field(default_factory=dict, description="Additional metadata")


@router.post("/generate-headlines", response_model=AdHeadlinesResponse)
async def generate_ad_headlines(
    request: AdHeadlinesRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate Google Ads headlines for drug/alcohol treatment programs.

    Requirements:
    - 15 headlines (or count specified in request)
    - Maximum 30 characters (including spaces)
    - First few words MUST clearly show help for drug/alcohol recovery
    - Inspired by facility website

    This endpoint generates conversion-optimized headlines that immediately
    communicate help for addiction recovery while staying within character limits.
    """
    try:
        logger.info(f"Generating {request.count} treatment ad headlines for {request.facilityName}")

        # Fetch facility website for inspiration
        website_content = fetch_url_content(request.facilityWebsite, max_length=4000)

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        client = anthropic.Anthropic(api_key=api_key)

        keywords_text = ", ".join(request.keywords) if request.keywords else "treatment, recovery, rehab"
        has_keywords = bool(request.keywords)

        prompt = f"""Create {request.count} Google Ads headlines for "{request.facilityName}" addiction treatment center.

**Facility Website for Inspiration:**
URL: {website_content['url']}
Content: {website_content['content']}

**CRITICAL REQUIREMENTS - FOLLOW EXACTLY:**
1. Each headline MUST be 28-30 characters (including spaces) - USE THE FULL SPACE AVAILABLE
2. First few words MUST clearly communicate help for drug or alcohol recovery
3. Lead with the solution/help offered (e.g., "Drug Rehab Help", "Alcohol Recovery Support", "Addiction Treatment")
4. You MUST incorporate at least ONE of these keywords in EVERY headline: {keywords_text}
5. Each headline must be UNIQUE - no repetitive structures or wording

**CHARACTER COUNT ENFORCEMENT:**
- Target: 29-30 characters is IDEAL
- Minimum acceptable: 28 characters
- Maximum allowed: 30 characters
- After writing each headline, COUNT the characters and adjust to fill 28-30 chars

**Style Guidelines:**
- Start with clear service identification ("Drug Rehab", "Alcohol Treatment", "Recovery Help", specific keywords like "LGBTQ", "Pet-Friendly")
- Be direct and action-oriented
- Use power words that inspire hope and action
- Professional yet compassionate tone
- Vary your approach - don't repeat the same formula

**Format (each line is ONE headline, COUNT CHARACTERS):**
[Headline 1 - must be 28-30 chars]
[Headline 2 - must be 28-30 chars]
[Headline 3 - must be 28-30 chars]
...

**Examples of PERFECT headlines (29-30 chars):**
LGBTQ Drug Rehab - Call 24/7 (29 chars) ✓
Pet-Friendly Addiction Help (27 chars - TOO SHORT)
Alcohol Recovery Starts Today (29 chars) ✓
Compassionate Drug Treatment (28 chars) ✓
LGBTQ+ Affirming Rehab Center (29 chars) ✓

**BAD Examples (don't do this):**
"Find Your Path" - doesn't mention recovery/treatment AND too short
"Drug Rehab Help" - only 15 chars, way too short
"We Care About You" - not specific AND doesn't include keywords
"Alcohol Rehab - Get Help" - only 24 chars, needs 4-6 more

**BEFORE RESPONDING:**
1. Generate {request.count} headlines
2. Count EVERY character including spaces for each one
3. If any headline is under 28 chars, ADD more descriptive words to reach 28-30
4. If any headline doesn't include a keyword from [{keywords_text}], rewrite it to include one
5. Ensure variety - no two headlines should use the same structure

Generate {request.count} unique, compelling headlines NOW. Make them 28-30 characters each."""

        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2000,
            temperature=0.8,
            messages=[{"role": "user", "content": prompt}]
        )

        content = message.content[0].text

        # Parse headlines - one per line
        headlines = []
        lines = content.strip().split('\n')

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Skip lines that are clearly formatting/instructions (not headlines)
            if line.startswith('#') or line.startswith('**') or 'Google Ads Headlines' in line:
                continue

            # Remove numbering if present
            if line and line[0].isdigit() and '.' in line[:5]:
                line = line.split('.', 1)[1].strip() if '.' in line else line

            # Remove any labels or notes in parentheses at the end
            if '(' in line:
                line = line.split('(')[0].strip()

            # Remove character count annotations like "✓" or "chars"
            if '✓' in line:
                line = line.split('✓')[0].strip()

            # Validate it mentions treatment/rehab/recovery/drug/alcohol
            line_lower = line.lower()
            has_recovery_reference = any(word in line_lower for word in [
                'drug', 'alcohol', 'addiction', 'recovery', 'rehab', 'treatment', 'sobriety', 'detox'
            ])

            if not has_recovery_reference:
                logger.warning(f"Skipping headline without recovery reference: {line}")
                continue

            # Only trim if significantly over 30 chars (>35), otherwise skip
            if len(line) > 35:
                logger.warning(f"Skipping headline too long ({len(line)} chars): {line}")
                continue
            elif len(line) > 30:
                # Try to trim at word boundary
                line = line[:30].rsplit(' ', 1)[0] if ' ' in line[:30] else line[:30]

            if line and len(line) >= 15:  # Minimum reasonable length
                relevance = score_keyword_relevance(request.keywords, line)
                headlines.append(AdHeadline(
                    text=line,
                    charCount=len(line),
                    relevanceScore=relevance["score"],
                    matchedKeywords=relevance["matched_keywords"],
                ))

        # Ensure we have enough headlines
        if len(headlines) < request.count:
            logger.warning(f"Generated {len(headlines)} headlines, expected {request.count}")

        # ============================================================================
        # QUALITY VALIDATION & REFINEMENT LOOP
        # ============================================================================
        short_headlines = [h for h in headlines if h.charCount < 28]
        short_percentage = len(short_headlines) / len(headlines) if headlines else 0

        # Check keyword incorporation if keywords were provided
        missing_keywords = []
        if has_keywords:
            keyword_list_lower = [k.lower() for k in request.keywords]
            for headline in headlines:
                headline_lower = headline.text.lower()
                has_any_keyword = any(kw in headline_lower for kw in keyword_list_lower)
                if not has_any_keyword:
                    missing_keywords.append(headline)

        missing_keyword_percentage = len(missing_keywords) / len(headlines) if headlines else 0

        # If >30% are problematic, trigger refinement
        needs_refinement = short_percentage > 0.3 or (has_keywords and missing_keyword_percentage > 0.3)

        if needs_refinement:
            logger.info(f"Quality check failed: {len(short_headlines)} short headlines ({short_percentage:.1%}), "
                       f"{len(missing_keywords)} missing keywords ({missing_keyword_percentage:.1%}). Triggering refinement...")

            # Build refinement prompt
            issues = []
            if short_headlines:
                issues.append(f"{len(short_headlines)} headlines are too short (under 28 chars)")
            if missing_keywords and has_keywords:
                issues.append(f"{len(missing_keywords)} headlines don't include any of the keywords: {keywords_text}")

            refinement_prompt = f"""The headlines you generated have quality issues:
{chr(10).join('- ' + issue for issue in issues)}

**Original headlines generated:**
{chr(10).join(f"{i+1}. {h.text} ({h.charCount} chars)" for i, h in enumerate(headlines))}

**Your task:**
Fix ONLY the problematic headlines. For each one:
1. If it's under 28 characters: ADD descriptive words to reach 28-30 characters
2. If it's missing keywords: INCORPORATE one of these keywords: {keywords_text}
3. Keep the recovery/treatment focus
4. Maintain variety - don't make them all sound the same

**Return ONLY the fixed headlines (one per line, no numbering, no char counts):**"""

            refinement_message = client.messages.create(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=2000,
                temperature=0.7,
                messages=[{"role": "user", "content": refinement_prompt}]
            )

            refined_content = refinement_message.content[0].text

            # Parse refined headlines
            refined_headlines = []
            refined_lines = refined_content.strip().split('\n')

            for line in refined_lines:
                line = line.strip()
                if not line:
                    continue

                # Skip lines that are clearly formatting/instructions
                if line.startswith('#') or line.startswith('**') or 'Google Ads Headlines' in line:
                    continue

                # Remove numbering if present
                if line and line[0].isdigit() and '.' in line[:5]:
                    line = line.split('.', 1)[1].strip() if '.' in line else line

                # Remove any labels or notes in parentheses
                if '(' in line:
                    line = line.split('(')[0].strip()

                # Remove character count annotations
                if '✓' in line:
                    line = line.split('✓')[0].strip()

                # Only trim if significantly over 30 chars
                if len(line) > 35:
                    logger.warning(f"Skipping refined headline too long ({len(line)} chars): {line}")
                    continue
                elif len(line) > 30:
                    # Try to trim at word boundary
                    line = line[:30].rsplit(' ', 1)[0] if ' ' in line[:30] else line[:30]

                if line and len(line) >= 15:
                    relevance = score_keyword_relevance(request.keywords, line)
                    refined_headlines.append(AdHeadline(
                        text=line,
                        charCount=len(line),
                        relevanceScore=relevance["score"],
                        matchedKeywords=relevance["matched_keywords"],
                    ))

            # Replace original headlines with refined ones (up to the count we have)
            headlines = refined_headlines[:request.count]
            logger.info(f"Refinement complete: Generated {len(refined_headlines)} improved headlines")

        logger.info(f"Generated {len(headlines)} treatment ad headlines")

        final_headlines = headlines[:request.count]
        keyword_coverage = {}
        if request.keywords:
            for kw in request.keywords:
                kw_lower = kw.lower()
                count = sum(1 for h in final_headlines if kw_lower in h.text.lower())
                keyword_coverage[kw] = {
                    "headlines_with_keyword": count,
                    "coverage_pct": round(count / len(final_headlines) * 100, 1) if final_headlines else 0.0,
                }

        return AdHeadlinesResponse(
            headlines=final_headlines,
            metadata={
                "facility": request.facilityName,
                "facilityWebsite": request.facilityWebsite,
                "keywords": request.keywords,
                "keyword_coverage": keyword_coverage,
                "style": "recovery_focused",
                "model": settings.ANTHROPIC_MODEL,
            }
        )

    except Exception as e:
        logger.error(f"Error generating headlines: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate headlines: {str(e)}"
        )


# ============================================================================
# Ad Descriptions Generation
# ============================================================================

class AdDescription(BaseModel):
    """Model for a single ad description"""
    text: str = Field(..., description="Ad description text")
    charCount: int = Field(..., description="Character count including spaces")
    relevanceScore: float = Field(0.0, description="Keyword relevance score (0.0–1.0)")
    matchedKeywords: List[str] = Field(default_factory=list, description="Keywords found in this description")


class AdDescriptionsRequest(BaseModel):
    """Request model for ad descriptions generation"""
    facilityName: str = Field(..., description="Name of the treatment facility")
    landingPageUrl: str = Field(..., description="URL of the landing page the ad points to")
    keywords: List[str] = Field(default_factory=list, description="Keywords to incorporate")
    count: int = Field(4, ge=1, le=10, description="Number of descriptions to generate")


class AdDescriptionsResponse(BaseModel):
    """Response model for generated ad descriptions"""
    descriptions: List[AdDescription] = Field(..., description="List of generated descriptions")
    metadata: dict = Field(default_factory=dict, description="Additional metadata")


@router.post("/generate-uplifting-descriptions", response_model=AdDescriptionsResponse)
async def generate_uplifting_descriptions(
    request: AdDescriptionsRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate uplifting Google Ads descriptions for drug/alcohol treatment programs.

    Requirements:
    - 10 descriptions (or count specified in request)
    - Exactly 90 characters (including spaces)
    - MUST reference drug or alcohol treatment programs/rehab
    - Uplifting, hopeful sentiment
    - Designed to nudge users into clicking the ad

    This endpoint generates conversion-optimized descriptions with empowering language
    that encourages action while maintaining a compassionate, hope-filled tone.
    """
    try:
        logger.info(f"Generating {request.count} uplifting treatment ad descriptions")

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        client = anthropic.Anthropic(api_key=api_key)

        keywords_text = ", ".join(request.keywords) if request.keywords else "treatment programs"

        prompt = f"""Create {request.count} Google Ads descriptions for "{request.facilityName}" addiction treatment center.

**STRICT REQUIREMENTS:**
1. Each description MUST be EXACTLY 90 characters (including spaces)
2. Each description MUST reference drug treatment, alcohol treatment, rehab programs, or recovery programs
3. Tone: Uplifting, hopeful, empowering - focus on transformation and new beginnings
4. Goal: Nudge users to click - use action words and hope-inspiring language
5. Keywords to naturally incorporate: {keywords_text}

**Style Guidelines:**
- Lead with hope and possibility ("Start Your Journey", "Transform Your Life", "Reclaim Your Future")
- Use empowering language ("you can", "we'll help", "proven approach")
- Include clear benefits (compassionate care, evidence-based, 24/7 support)
- Create urgency without pressure ("Call Today", "Begin Now", "Take the First Step")
- Avoid negative language - focus on positive outcomes
- Be authentic and warm, not clinical or cold

**Format (each line is ONE description):**
[Description 1 - exactly 90 chars]
[Description 2 - exactly 90 chars]
[Description 3 - exactly 90 chars]
...

**Examples of good descriptions (90 chars):**
Transform your life with compassionate alcohol rehab. 24/7 support. Call today for help.
Start your recovery journey now. Expert drug treatment programs. You deserve a fresh start.
Overcome addiction with proven rehab programs. We're here to help you heal & thrive today.

Generate {request.count} unique, compelling descriptions now. COUNT EVERY CHARACTER INCLUDING SPACES."""

        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2000,
            temperature=0.9,
            messages=[{"role": "user", "content": prompt}]
        )

        content = message.content[0].text

        # Parse descriptions - one per line
        descriptions = []
        lines = content.strip().split('\n')

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Remove numbering if present
            if line and line[0].isdigit() and '.' in line[:5]:
                line = line.split('.', 1)[1].strip() if '.' in line else line

            # Remove any labels or notes in parentheses at the end
            if '(' in line:
                line = line.split('(')[0].strip()

            # Validate it mentions treatment/rehab/recovery
            line_lower = line.lower()
            has_treatment_reference = any(word in line_lower for word in [
                'treatment', 'rehab', 'recovery', 'addiction', 'alcohol', 'drug',
                'sobriety', 'healing', 'program'
            ])

            if not has_treatment_reference:
                logger.warning(f"Skipping description without treatment reference: {line}")
                continue

            # Adjust to exactly 90 characters
            char_count = len(line)
            if char_count > 90:
                # Trim to 90
                line = line[:87] + "..."
                char_count = 90
            elif char_count < 90:
                # Try to pad naturally or just note the actual count
                pass  # We'll keep it as-is and report actual count

            relevance = score_keyword_relevance(request.keywords, line)
            if request.keywords and relevance["score"] == 0.0:
                logger.warning(f"Description missing all keywords ({relevance['score']}): {line}")

            descriptions.append(AdDescription(
                text=line,
                charCount=len(line),
                relevanceScore=relevance["score"],
                matchedKeywords=relevance["matched_keywords"],
            ))

        # Ensure we have enough descriptions
        if len(descriptions) < request.count:
            logger.warning(f"Generated {len(descriptions)} descriptions, expected {request.count}")

        logger.info(f"Generated {len(descriptions)} uplifting treatment descriptions")

        final_descriptions = descriptions[:request.count]
        keyword_coverage = {}
        if request.keywords:
            for kw in request.keywords:
                kw_lower = kw.lower()
                count = sum(1 for d in final_descriptions if kw_lower in d.text.lower())
                keyword_coverage[kw] = {
                    "descriptions_with_keyword": count,
                    "coverage_pct": round(count / len(final_descriptions) * 100, 1) if final_descriptions else 0.0,
                }

        return AdDescriptionsResponse(
            descriptions=final_descriptions,
            metadata={
                "facility": request.facilityName,
                "keywords": request.keywords,
                "keyword_coverage": keyword_coverage,
                "style": "uplifting_treatment_focused",
                "sentiment": "hopeful",
                "model": settings.ANTHROPIC_MODEL,
            }
        )

    except Exception as e:
        logger.error(f"Error generating uplifting descriptions: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate descriptions: {str(e)}"
        )


@router.post("/generate-descriptions", response_model=AdDescriptionsResponse)
async def generate_ad_descriptions(
    request: AdDescriptionsRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate Google Ads descriptions (max 90 characters each).

    This endpoint:
    1. Analyzes the landing page content
    2. Generates compelling ad descriptions
    3. Ensures each description is ≤90 characters
    4. Returns multiple variations for A/B testing
    """
    try:
        logger.info(f"Generating {request.count} ad descriptions for {request.facilityName}")

        # Fetch landing page content
        landing_page = fetch_url_content(request.landingPageUrl)

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        client = anthropic.Anthropic(api_key=api_key)

        keywords_text = ", ".join(request.keywords) if request.keywords else "treatment services"

        prompt = f"""I'm creating Google Ads for "{request.facilityName}" that will link to this landing page:

**Landing Page:**
URL: {landing_page['url']}
Title: {landing_page['title']}
Content: {landing_page['content'][:3000]}

**Task:** Create {request.count} compelling Google Ads descriptions.

**Requirements:**
- Maximum 90 characters per description (including spaces)
- Keywords to incorporate naturally: {keywords_text}
- Each description should be unique and compelling
- Focus on benefits, urgency, and calls-to-action
- Professional, empathetic tone for addiction treatment
- Conversion-optimized language

**Format your response as:**
1. [Description text] (Character count: XX)
2. [Description text] (Character count: XX)
...

Make each description as close to 90 characters as possible while maintaining quality."""

        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2000,
            temperature=0.8,
            messages=[{"role": "user", "content": prompt}]
        )

        content = message.content[0].text

        # Parse descriptions
        descriptions = []
        lines = content.strip().split('\n')

        for line in lines:
            line = line.strip()
            if not line or not line[0].isdigit():
                continue

            # Remove numbering and character count note
            text = line.split('.', 1)[1] if '.' in line else line
            text = text.split('(Character count:')[0] if '(Character count:' in text else text
            text = text.strip()

            # Ensure it's within limit
            if len(text) > 90:
                text = text[:87] + "..."

            if text:
                relevance = score_keyword_relevance(request.keywords, text)
                descriptions.append(AdDescription(
                    text=text,
                    charCount=len(text),
                    relevanceScore=relevance["score"],
                    matchedKeywords=relevance["matched_keywords"],
                ))

        # Ensure we have the requested count
        if len(descriptions) < request.count:
            logger.warning(f"Only generated {len(descriptions)} descriptions, expected {request.count}")

        logger.info(f"Generated {len(descriptions)} ad descriptions")

        final_descriptions = descriptions[:request.count]
        keyword_coverage = {}
        if request.keywords:
            for kw in request.keywords:
                kw_lower = kw.lower()
                count = sum(1 for d in final_descriptions if kw_lower in d.text.lower())
                keyword_coverage[kw] = {
                    "descriptions_with_keyword": count,
                    "coverage_pct": round(count / len(final_descriptions) * 100, 1) if final_descriptions else 0.0,
                }

        return AdDescriptionsResponse(
            descriptions=final_descriptions,
            metadata={
                "facility": request.facilityName,
                "landingPageUrl": request.landingPageUrl,
                "keywords": request.keywords,
                "keyword_coverage": keyword_coverage,
                "model": settings.ANTHROPIC_MODEL,
            }
        )

    except Exception as e:
        logger.error(f"Error generating ad descriptions: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate ad descriptions: {str(e)}"
        )


# ============================================================================
# Sitelinks Generation
# ============================================================================

class Sitelink(BaseModel):
    """Model for a single sitelink"""
    title: str = Field(..., description="Sitelink title (max 25 chars)")
    description1: str = Field(..., description="First description (max 35 chars)")
    description2: str = Field(..., description="Second description (max 35 chars)")
    url: str = Field(..., description="Destination URL with anchor")

    relevanceScore: float = Field(0.0, description="Keyword relevance score (0.0–1.0)")
    matchedKeywords: List[str] = Field(default_factory=list, description="Keywords found in this sitelink")

    @validator('title')
    def validate_title_length(cls, v):
        if len(v) > 25:
            raise ValueError(f"Title must be ≤25 characters, got {len(v)}")
        return v

    @validator('description1', 'description2')
    def validate_description_length(cls, v):
        if len(v) > 35:
            raise ValueError(f"Description must be ≤35 characters, got {len(v)}")
        return v


class SitelinksRequest(BaseModel):
    """Request model for sitelinks generation"""
    facilityName: str = Field(..., description="Name of the treatment facility")
    landingPageUrl: str = Field(..., description="Base URL of the landing page")
    keywords: List[str] = Field(default_factory=list, description="Keywords to reference")
    count: int = Field(20, ge=1, le=25, description="Number of sitelinks to generate")


class SitelinksResponse(BaseModel):
    """Response model for generated sitelinks"""
    sitelinks: List[Sitelink] = Field(..., description="List of generated sitelinks")
    metadata: dict = Field(default_factory=dict, description="Additional metadata")


@router.post("/generate-sitelinks", response_model=SitelinksResponse)
async def generate_sitelinks(
    request: SitelinksRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate Google Ads sitelinks with titles and descriptions.

    This endpoint:
    1. Analyzes the landing page structure
    2. Generates sitelinks with proper character limits:
       - Title: 25 characters
       - Description 1: 35 characters
       - Description 2: 35 characters
    3. Creates anchor URLs pointing to page sections
    4. Returns formatted sitelinks ready for Google Ads
    """
    try:
        logger.info(f"Generating {request.count} sitelinks for {request.facilityName}")

        # Fetch landing page content
        landing_page = fetch_url_content(request.landingPageUrl)

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        client = anthropic.Anthropic(api_key=api_key)

        keywords_text = ", ".join(request.keywords) if request.keywords else "treatment services"

        prompt = f"""I'm creating Google Ads sitelinks for "{request.facilityName}" pointing to different sections of this landing page:

**Landing Page:**
URL: {landing_page['url']}
Title: {landing_page['title']}
Content: {landing_page['content'][:4000]}

**Task:** Create {request.count} sitelinks that point to different sections or topics on this page.

**Requirements:**
- Title: Maximum 25 characters (including spaces)
- Description 1: Maximum 35 characters (including spaces)
- Description 2: Maximum 35 characters (including spaces)
- URL: {request.landingPageUrl}#[section-name] (use dashes for spaces)

**Format your response exactly as (no labels, just values on separate lines):**
1. [Title text - max 25 chars]
   [Description 1 text - max 35 chars]
   [Description 2 text - max 35 chars]
   [URL with anchor]

2. [Title text - max 25 chars]
   [Description 1 text - max 35 chars]
   [Description 2 text - max 35 chars]
   [URL with anchor]

**Example:**
Addiction Recovery with Pets
Heal alongside your furry friend
Tailored, pet-welcoming programs
https://example.com#section-name

**Guidelines:**
- Make each character count - be concise and compelling
- Focus on key services, benefits, and topics from the landing page
- Use action-oriented language
- Create section anchors that make sense (e.g., #our-approach, #insurance, #admissions)
- Stay within character limits - they are STRICT
- Professional, empathetic tone for addiction treatment

Generate {request.count} unique sitelinks now."""

        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=4000,
            temperature=0.7,
            messages=[{"role": "user", "content": prompt}]
        )

        content = message.content[0].text

        # Debug: Log the raw content from Claude
        logger.info(f"Raw Claude response for sitelinks:\n{content}\n")

        # Parse sitelinks - expected format is 4 lines per sitelink (no labels)
        # Line 1: Title
        # Line 2: Description 1
        # Line 3: Description 2
        # Line 4: URL
        sitelinks = []
        lines = [line.strip() for line in content.strip().split('\n') if line.strip()]

        logger.info(f"Parsing {len(lines)} lines")

        i = 0
        while i < len(lines):
            line = lines[i]

            # Skip numbered list markers (e.g., "1.", "2.")
            if line and line[0].isdigit() and '.' in line[:5]:
                line = line.split('.', 1)[1].strip() if '.' in line else line
                if not line:  # If line was just a number, skip it
                    i += 1
                    continue

            # We need 4 consecutive non-empty lines for a complete sitelink
            if i + 3 < len(lines):
                title = line
                desc1 = lines[i + 1]
                desc2 = lines[i + 2]
                url = lines[i + 3]

                # Skip numbered markers on subsequent lines too
                for idx, text in enumerate([desc1, desc2, url]):
                    if text and text[0].isdigit() and '.' in text[:5]:
                        parts = text.split('.', 1)
                        if len(parts) > 1:
                            if idx == 0:
                                desc1 = parts[1].strip()
                            elif idx == 1:
                                desc2 = parts[1].strip()
                            else:
                                url = parts[1].strip()

                # Enforce character limits
                if len(title) > 25:
                    title = title[:25]
                if len(desc1) > 35:
                    desc1 = desc1[:35]
                if len(desc2) > 35:
                    desc2 = desc2[:35]

                # Ensure URL starts with http
                if not url.startswith('http'):
                    url = request.landingPageUrl + ('' if '#' in url else '#') + url.lstrip('#')

                try:
                    combined_text = f"{title} {desc1} {desc2}"
                    relevance = score_keyword_relevance(request.keywords, combined_text)
                    sitelink = Sitelink(
                        title=title,
                        description1=desc1,
                        description2=desc2,
                        url=url,
                        relevanceScore=relevance["score"],
                        matchedKeywords=relevance["matched_keywords"],
                    )
                    sitelinks.append(sitelink)
                    logger.info(f"Added sitelink: {title}")
                except Exception as e:
                    logger.warning(f"Invalid sitelink: {e} - Title: {title}")

                # Move to next sitelink (skip the 4 lines we just processed)
                i += 4
            else:
                # Not enough lines left for a complete sitelink
                logger.warning(f"Incomplete sitelink at line {i}, only {len(lines) - i} lines remaining")
                break

        logger.info(f"Generated {len(sitelinks)} sitelinks")

        final_sitelinks = sitelinks[:request.count]
        keyword_coverage = {}
        if request.keywords:
            for kw in request.keywords:
                kw_lower = kw.lower()
                count = sum(
                    1 for s in final_sitelinks
                    if kw_lower in f"{s.title} {s.description1} {s.description2}".lower()
                )
                keyword_coverage[kw] = {
                    "sitelinks_with_keyword": count,
                    "coverage_pct": round(count / len(final_sitelinks) * 100, 1) if final_sitelinks else 0.0,
                }

        return SitelinksResponse(
            sitelinks=final_sitelinks,
            metadata={
                "facility": request.facilityName,
                "landingPageUrl": request.landingPageUrl,
                "keywords": request.keywords,
                "keyword_coverage": keyword_coverage,
                "model": settings.ANTHROPIC_MODEL,
            }
        )

    except Exception as e:
        logger.error(f"Error generating sitelinks: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate sitelinks: {str(e)}"
        )
