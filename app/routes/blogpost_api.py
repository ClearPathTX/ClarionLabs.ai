"""
Blogpost API Routes

FastAPI endpoints for AI-powered blog post generation for treatment facilities.
"""

from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, AsyncGenerator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import get_current_user, validate_url_safe
from app.core.config import settings
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from loguru import logger
import anthropic
import os
import requests
from bs4 import BeautifulSoup
import time
import json
import re
import asyncio
from html.parser import HTMLParser

router = APIRouter(prefix="/blogpost", tags=["Blogpost"])


def _post_process_html(content: str) -> str:
    """
    Post-process generated HTML to fix common issues:
    1. Convert plain citations [1] to clickable superscript links
    2. Ensure article wrapper exists
    3. Add missing div wrappers for meta-description, faq-item, cta-option
    4. Fix HTML structure compliance

    Args:
        content: Raw HTML content from Claude

    Returns:
        Processed HTML with all fixes applied
    """

    # Fix 1: Convert plain citations [1], [2], etc. to clickable superscript links
    # Match [N] where N is a number, but NOT inside HTML tags
    def replace_citation(match):
        num = match.group(1)
        # Check if already formatted correctly
        if match.group(0).startswith('<sup>'):
            return match.group(0)
        return f'<sup><a href="#ref{num}">[{num}]</a></sup>'

    # Replace plain [N] citations that aren't already wrapped in <sup>
    # This pattern matches [N] not preceded by <sup><a href="#refN">
    content = re.sub(r'(?<!>)\[(\d+)\](?!<)', replace_citation, content)

    # Fix 2: Ensure <article> wrapper
    if not content.strip().startswith('<article>'):
        content = '<article>\n' + content
    if not content.strip().endswith('</article>'):
        content = content + '\n</article>'

    # Fix 3: Wrap meta description if missing div wrapper
    # Look for meta description content not wrapped in <div class="meta-description">
    if '<div class="meta-description">' not in content:
        # Find meta description section and wrap it
        meta_pattern = r'(<h2>Meta Description</h2>\s*<p>.*?</p>)'
        content = re.sub(
            meta_pattern,
            r'<div class="meta-description">\1</div>',
            content,
            flags=re.DOTALL
        )

    # Fix 4: Wrap FAQ items if missing div wrappers
    # Find Q: patterns not wrapped in <div class="faq-item">
    faq_section_pattern = r'(<section id="faqs">.*?</section>)'

    def fix_faq_section(match):
        section = match.group(1)
        # Check if already has faq-item divs
        if '<div class="faq-item">' in section:
            return section

        # Wrap each Q:/A: pair in faq-item div
        faq_pattern = r'(<h3>Q:.*?</h3>\s*<p><strong>A:</strong>.*?</p>)'
        section = re.sub(
            faq_pattern,
            r'<div class="faq-item">\1</div>',
            section,
            flags=re.DOTALL
        )
        return section

    content = re.sub(faq_section_pattern, fix_faq_section, content, flags=re.DOTALL)

    # Fix 5: Wrap CTA options if missing div wrappers
    # Find Option N: patterns not wrapped in <div class="cta-option">
    cta_section_pattern = r'(<section id="cta-examples">.*?</section>)'

    def fix_cta_section(match):
        section = match.group(1)
        # Check if already has cta-option divs
        if '<div class="cta-option">' in section:
            return section

        # Wrap each Option N: block in cta-option div
        cta_pattern = r'(<h3>Option \d+:.*?</h3>\s*<p>.*?</p>)'
        section = re.sub(
            cta_pattern,
            r'<div class="cta-option">\1</div>',
            section,
            flags=re.DOTALL
        )
        return section

    content = re.sub(cta_section_pattern, fix_cta_section, content, flags=re.DOTALL)

    # Fix 6: Ensure proper spacing and formatting
    # Remove any leading/trailing whitespace
    content = content.strip()

    logger.debug("Post-processing complete: fixed citations, article wrapper, and div containers")

    return content


def fetch_url_content(url: str, max_length: int = 5000) -> Dict[str, str]:
    """
    Fetch and extract text content from a URL.

    Args:
        url: The URL to fetch
        max_length: Maximum length of extracted text (to avoid token limits)

    Returns:
        Dictionary with 'url', 'title', and 'content' keys
    """
    try:
        validate_url_safe(url)
        logger.info(f"Fetching content from: {url}")

        # Add headers to mimic a browser request
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        # Parse HTML
        soup = BeautifulSoup(response.text, 'html.parser')

        # Remove script and style elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()

        # Get title
        title = soup.title.string if soup.title else "No title"

        # Extract text content
        text = soup.get_text(separator=' ', strip=True)

        # Clean up whitespace
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        text = ' '.join(chunk for chunk in chunks if chunk)

        # Truncate if too long
        if len(text) > max_length:
            text = text[:max_length] + "..."

        logger.info(f"Successfully fetched {len(text)} characters from {url}")

        return {
            'url': url,
            'title': title,
            'content': text
        }

    except requests.exceptions.Timeout:
        logger.warning(f"Timeout fetching {url}")
        return {'url': url, 'title': 'Timeout', 'content': 'Could not fetch content: Request timed out'}
    except requests.exceptions.RequestException as e:
        logger.warning(f"Error fetching {url}: {str(e)}")
        return {'url': url, 'title': 'Error', 'content': f'Could not fetch content: {str(e)}'}
    except Exception as e:
        logger.error(f"Unexpected error fetching {url}: {str(e)}")
        return {'url': url, 'title': 'Error', 'content': f'Unexpected error: {str(e)}'}


def fetch_all_sources(source_urls: List[str]) -> List[Dict[str, str]]:
    """
    Fetch content from multiple source URLs with rate limiting.

    Args:
        source_urls: List of URLs to fetch

    Returns:
        List of dictionaries containing URL, title, and content
    """
    fetched_sources = []

    for i, url in enumerate(source_urls):
        # Add small delay between requests to be respectful
        if i > 0:
            time.sleep(0.5)

        source_data = fetch_url_content(url)
        fetched_sources.append(source_data)

    return fetched_sources


class CSVAnalysisRequest(BaseModel):
    """Request model for CSV analysis"""
    csvContent: str = Field(..., description="Raw CSV file content")
    focusKeyword: str = Field(..., description="Main keyword for context")


class CSVAnalysisResponse(BaseModel):
    """Response model for CSV analysis"""
    keywords: List[str] = Field(..., description="Extracted keywords")
    highValueKeywords: List[str] = Field(default_factory=list, description="High-value target keywords")
    lowCompetitionKeywords: List[str] = Field(default_factory=list, description="Low competition opportunities")
    strategy: str = Field(..., description="Strategic recommendations for content")
    metadata: dict = Field(default_factory=dict, description="Additional insights")


class BlogpostRequest(BaseModel):
    """Request model for blog post generation"""
    facilityName: str = Field(..., description="Name of the treatment facility")
    facilityWebsite: Optional[str] = Field(None, description="Facility website URL for reference")
    focusKeyword: str = Field(..., description="Main SEO keyword to focus on")
    secondaryKeywords: List[str] = Field(default_factory=list, description="Additional keywords to incorporate (from CSV)")
    csvAnalysis: Optional[dict] = Field(None, description="CSV analysis results from Claude")
    title: str = Field(..., description="Article title")
    serpTitle: Optional[str] = Field(None, description="SERP title (defaults to title)")
    sources: List[str] = Field(default_factory=list, description="List of source URLs to reference")
    targetAudience: Optional[str] = Field(None, description="Target audience description")
    wordCountMin: int = Field(900, ge=500, le=5000, description="Minimum word count")
    wordCountMax: int = Field(1500, ge=500, le=5000, description="Maximum word count")
    subheadings: List[str] = Field(default_factory=list, description="List of required subheadings")


class BlogpostResponse(BaseModel):
    """Response model for generated blog post"""
    content: str = Field(..., description="Generated blog post content in markdown")
    wordCount: int = Field(..., description="Actual word count of generated content")
    metadata: dict = Field(default_factory=dict, description="Additional metadata")


@router.post("/analyze-csv", response_model=CSVAnalysisResponse)
async def analyze_csv(
    request: CSVAnalysisRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Analyze CSV data with Claude to extract keyword insights and strategy.

    This endpoint:
    1. Receives raw CSV content
    2. Uses Claude to intelligently analyze the data
    3. Extracts keywords, search volumes, difficulty, competition
    4. Provides strategic recommendations for content optimization
    5. Returns structured insights to inform blog generation
    """
    try:
        logger.info(f"Analyzing CSV data for keyword: {request.focusKeyword}")

        # Get Claude API key from environment
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        # Initialize Claude client
        client = anthropic.Anthropic(api_key=api_key)

        # Construct analysis prompt
        analysis_prompt = f"""Analyze this CSV data containing keyword information. The main focus keyword is: "{request.focusKeyword}"

CSV Data:
{request.csvContent}

Please analyze this data and provide strategic insights in the following JSON format:

{{
  "keywords": ["list", "of", "all", "keywords"],
  "highValueKeywords": ["keywords with high search volume and/or good opportunity"],
  "lowCompetitionKeywords": ["keywords with lower difficulty/competition"],
  "strategy": "2-3 sentences with strategic recommendations for keyword usage in content. Prioritize which keywords to target and why.",
  "metadata": {{
    "totalKeywords": number,
    "avgSearchVolume": number or null,
    "avgDifficulty": number or null,
    "dataColumns": ["list of column names found"],
    "insights": "Any other relevant insights about the data"
  }}
}}

IMPORTANT:
- Extract ALL relevant keywords from the CSV
- If the CSV has columns like "volume", "search volume", "difficulty", "competition", "CPC", use those to inform your strategy
- Identify which keywords have the best opportunity (high volume + low competition)
- Provide actionable recommendations for content strategy
- Return ONLY valid JSON, no other text"""

        # Call Claude for analysis
        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=8000,  # Increased for larger CSVs
            temperature=0.3,  # Lower temperature for more consistent analysis
            messages=[
                {
                    "role": "user",
                    "content": analysis_prompt
                }
            ]
        )

        # Extract and parse response
        analysis_text = message.content[0].text

        # Try to extract JSON if Claude added extra text
        # Look for JSON object in the response
        json_match = re.search(r'\{.*\}', analysis_text, re.DOTALL)
        if json_match:
            analysis_text = json_match.group(0)

        analysis_data = json.loads(analysis_text)

        logger.info(f"CSV analysis complete. Found {len(analysis_data.get('keywords', []))} keywords")

        return CSVAnalysisResponse(
            keywords=analysis_data.get("keywords", []),
            highValueKeywords=analysis_data.get("highValueKeywords", []),
            lowCompetitionKeywords=analysis_data.get("lowCompetitionKeywords", []),
            strategy=analysis_data.get("strategy", ""),
            metadata=analysis_data.get("metadata", {})
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude's JSON response: {str(e)}")
        logger.error(f"Response was: {analysis_text}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to parse analysis results: {str(e)}"
        )
    except anthropic.APIError as e:
        logger.error(f"Claude API error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI service error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error analyzing CSV: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to analyze CSV: {str(e)}"
        )


@router.post("/generate", response_model=BlogpostResponse)
async def generate_blogpost(
    request: BlogpostRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate a blog post for a treatment facility using Claude AI.

    This endpoint:
    1. Accepts blog post configuration and requirements
    2. Constructs a detailed prompt based on the example format
    3. Uses Claude to generate high-quality, SEO-optimized content
    4. Returns the generated blog post in markdown format

    The generated content follows:
    - GQ magazine writing style (sophisticated yet accessible)
    - EEAT compliance (Experience, Expertise, Authoritativeness, Trustworthiness)
    - SEO best practices with natural keyword integration
    - 40% sentences with transition words
    - Proper structure with introduction, body sections, conclusion
    - FAQ section and call-to-action examples
    """
    try:
        logger.info(f"Generating blog post for {request.facilityName} - Topic: {request.focusKeyword}")

        # Fetch source content if URLs are provided
        fetched_sources = []
        if request.sources:
            logger.info(f"Fetching content from {len(request.sources)} source URLs...")
            fetched_sources = fetch_all_sources(request.sources)
            logger.info(f"Successfully fetched {len(fetched_sources)} sources")

        # Get Claude API key from environment
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Claude API key not configured"
            )

        # Initialize Claude client
        client = anthropic.Anthropic(api_key=api_key)

        # Construct the detailed prompt with fetched source content
        prompt = _construct_blog_prompt(request, fetched_sources)

        # Generate blog post using Claude
        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=16000,  # Increased to allow complete output with all sections
            temperature=0.7,
            system=_get_system_prompt(),
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        # Extract the generated content
        generated_content = message.content[0].text

        # Post-process HTML to fix structure issues
        generated_content = _post_process_html(generated_content)

        # Calculate word count (strip HTML tags first)
        from html.parser import HTMLParser
        class HTMLStripper(HTMLParser):
            def __init__(self):
                super().__init__()
                self.text = []
            def handle_data(self, data):
                self.text.append(data)
            def get_text(self):
                return ' '.join(self.text)

        stripper = HTMLStripper()
        stripper.feed(generated_content)
        plain_text = stripper.get_text()
        word_count = len(plain_text.split())

        logger.info(f"Blog post generated successfully. Word count: {word_count}")

        return BlogpostResponse(
            content=generated_content,
            wordCount=word_count,
            metadata={
                "facility": request.facilityName,
                "focusKeyword": request.focusKeyword,
                "title": request.title,
                "targetWordCount": f"{request.wordCountMin}-{request.wordCountMax}",
                "model": settings.ANTHROPIC_MODEL
            }
        )

    except anthropic.APIError as e:
        logger.error(f"Claude API error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI service error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error generating blog post: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate blog post: {str(e)}"
        )


@router.post("/generate-stream")
async def generate_blogpost_stream(
    request: BlogpostRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Generate a blog post with streaming support for real-time content updates.

    This endpoint streams both status updates and content generation in real-time
    using Server-Sent Events (SSE) format.
    """

    async def generate_stream() -> AsyncGenerator[str, None]:
        try:
            # Send initial status
            yield f"data: {json.dumps({'type': 'status', 'message': 'Starting blog post generation...'})}\n\n"
            await asyncio.sleep(0.1)

            # Fetch source content if URLs are provided
            fetched_sources = []
            if request.sources:
                yield f"data: {json.dumps({'type': 'status', 'message': f'Fetching content from {len(request.sources)} sources...'})}\n\n"
                await asyncio.sleep(0.1)

                # Run fetch_all_sources in thread pool since it's synchronous
                loop = asyncio.get_event_loop()
                fetched_sources = await loop.run_in_executor(None, fetch_all_sources, request.sources)

                yield f"data: {json.dumps({'type': 'status', 'message': f'Successfully fetched {len(fetched_sources)} sources'})}\n\n"
                await asyncio.sleep(0.1)

            # Get Claude API key
            api_key = os.getenv("ANTHROPIC_API_KEY")
            if not api_key:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Claude API key not configured'})}\n\n"
                return

            # Initialize Claude client
            client = anthropic.Anthropic(api_key=api_key)

            # Construct prompt
            yield f"data: {json.dumps({'type': 'status', 'message': 'Constructing prompt and initializing AI...'})}\n\n"
            await asyncio.sleep(0.1)

            prompt = _construct_blog_prompt(request, fetched_sources)

            # Stream generation
            yield f"data: {json.dumps({'type': 'status', 'message': 'Generating content... (this may take 30-60 seconds)'})}\n\n"
            await asyncio.sleep(0.1)

            # Use streaming API
            full_content = ""

            with client.messages.stream(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=16000,
                temperature=0.7,
                system=_get_system_prompt(),
                messages=[
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            ) as stream:
                for text in stream.text_stream:
                    full_content += text
                    # Send content chunks
                    yield f"data: {json.dumps({'type': 'content', 'chunk': text})}\n\n"
                    await asyncio.sleep(0)  # Yield control to event loop

            # Post-process HTML to fix structure issues
            yield f"data: {json.dumps({'type': 'status', 'message': 'Applying post-processing fixes...'})}\n\n"
            await asyncio.sleep(0.1)

            processed_content = _post_process_html(full_content)

            # Send replacement content with all fixes applied
            yield f"data: {json.dumps({'type': 'replace', 'content': processed_content})}\n\n"
            await asyncio.sleep(0.1)

            # Calculate word count (strip HTML tags first)
            from html.parser import HTMLParser
            class HTMLStripper(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.text = []
                def handle_data(self, data):
                    self.text.append(data)
                def get_text(self):
                    return ' '.join(self.text)

            stripper = HTMLStripper()
            stripper.feed(processed_content)
            plain_text = stripper.get_text()
            word_count = len(plain_text.split())

            # Send completion event
            yield f"data: {json.dumps({'type': 'complete', 'wordCount': word_count, 'message': 'Blog post generated successfully!'})}\n\n"

            logger.info(f"Blog post streamed successfully. Word count: {word_count}")

        except anthropic.APIError as e:
            logger.error(f"Claude API error during streaming: {str(e)}")
            yield f"data: {json.dumps({'type': 'error', 'message': f'AI service error: {str(e)}'})}\n\n"
        except Exception as e:
            logger.error(f"Error during streaming generation: {str(e)}")
            yield f"data: {json.dumps({'type': 'error', 'message': f'Failed to generate blog post: {str(e)}'})}\n\n"

    return StreamingResponse(
        generate_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"  # Disable nginx buffering
        }
    )


def _get_system_prompt() -> str:
    """Get the system prompt for blog post generation"""
    return """You are an expert SEO content writer adopting a sophisticated GQ magazine style. Your writing must be elegant yet accessible, engaging yet informative, authoritative yet conversational.

CRITICAL: You MUST output ONLY valid HTML. Do NOT use markdown. Do NOT use plain text. EVERY response must be pure HTML starting with <article> and ending with </article>.

WRITING STYLE - GQ MAGAZINE APPROACH:

Adopt a natural, organic tone similar to GQ magazine with these characteristics:

1. **Sophisticated yet Accessible Language:**
   - Use elevated vocabulary balanced with clarity
   - Blend sophisticated terms with simpler explanations
   - Make complex topics understandable without condescension

2. **Conversational and Relatable:**
   - Write as if engaging in one-on-one conversation
   - Use second person ("you") to create intimacy
   - Maintain warmth while demonstrating expertise

3. **Vivid and Descriptive:**
   - Use vivid descriptions to help readers visualize concepts
   - Paint pictures with words
   - Make abstract ideas concrete through imagery

4. **Witty and Insightful:**
   - Incorporate subtle wit and clever analogies
   - Keep content engaging without being frivolous
   - Balance seriousness with approachability

5. **Storytelling Elements:**
   - Include relevant anecdotes when appropriate
   - Use narrative techniques to maintain engagement
   - Make information memorable through story

6. **Authoritative yet Approachable:**
   - Demonstrate deep expertise
   - Maintain friendly, accessible tone
   - Balance confidence with humility

EXAMPLE OF DESIRED TONE:
"In the vibrant streets of Milan, where timeless elegance intertwines with cutting-edge fashion, a new wave of designers is redefining what it means to dress with purpose. It's not merely about the threads you wear—it's about crafting a statement that speaks volumes without saying a word."

MANDATORY SENTENCE STRUCTURE:
- 40% of sentences MUST contain transition words (Moreover, Furthermore, Consequently, Additionally, However, etc.)
- 25% of sentences cannot exceed 20 words
- NO repetitive sentence beginnings - vary your opening words
- Average 15-18 words per sentence overall
- Maximum 2 paragraphs per section
- Keep paragraphs SHORT (2-3 sentences maximum)

EEAT COMPLIANCE (Experience, Expertise, Authoritativeness, Trustworthiness):
- Demonstrate firsthand understanding and experience
- Reference credible, authoritative sources
- Establish expertise through detailed, accurate information
- Build trust through transparent, honest communication

ANTI-AI DETECTION:
- Write naturally with human-like variation
- Avoid formulaic patterns
- Use diverse sentence structures
- Include subtle personality and voice
- Make content genuinely original and valuable

SEO REQUIREMENTS:
- Target 2% keyword density (natural integration)
- Use keywords in headings, introduction, and conclusion
- Maintain readability while optimizing for search

Your content must pass as human-written while achieving top SEO performance."""


def _construct_blog_prompt(request: BlogpostRequest, fetched_sources: List[Dict[str, str]] = None) -> str:
    """Construct the detailed prompt for blog generation"""

    # Format sources with fetched content
    if fetched_sources and len(fetched_sources) > 0:
        sources_text = "**Source Material (read and reference this content):**\n\n"
        for i, source in enumerate(fetched_sources, 1):
            sources_text += f"[Source {i}] {source['url']}\n"
            sources_text += f"Title: {source['title']}\n"
            sources_text += f"Content: {source['content'][:3000]}...\n\n"  # Limit each source to 3000 chars
    elif request.sources:
        sources_text = "**Source URLs to reference:**\n" + "\n".join(request.sources)
    else:
        sources_text = "No specific sources provided - use general authoritative sources on addiction treatment."

    # Format subheadings
    subheadings_text = "\n".join(request.subheadings) if request.subheadings else "Create appropriate subheadings based on the topic."

    # Build the prompt
    prompt = f"""CRITICAL FORMAT REQUIREMENT: Output ONLY HTML. Start with <article> and end with </article>. Do NOT use markdown. Do NOT use plain text formatting.

I need you to write a blog article for "{request.facilityName}" - a drug and alcohol treatment center. This article will be used for their blog page and must be written from the facility's perspective.

**Article Requirements:**
- Length: {request.wordCountMin} to {request.wordCountMax} words
- Focus Keyword: {request.focusKeyword}
- Title: {request.title}
- SERP Title: {request.serpTitle or request.title}
"""

    if request.facilityWebsite:
        prompt += f"- Facility Website: {request.facilityWebsite} (use for reference about their services)\n"

    if request.targetAudience:
        prompt += f"- Target Audience: {request.targetAudience}\n"

    prompt += f"""
{sources_text}

IMPORTANT: Use the source content above to inform your writing. Reference specific facts, statistics, and insights from these sources.

**CRITICAL CITATION FORMAT - MUST FOLLOW EXACTLY:**
- ALL in-text citations MUST be clickable superscript links
- Format: <sup><a href="#ref1">[1]</a></sup>
- Example in text: "Studies show that treatment works<sup><a href="#ref1">[1]</a></sup> for most patients."
- NEVER use plain [1] without the <sup> and <a> tags
- Each citation number must link to its corresponding reference at the bottom
"""

    # Add CSV analysis insights if provided
    if request.csvAnalysis:
        prompt += f"""
**CSV KEYWORD ANALYSIS & STRATEGIC INSIGHTS:**

Claude has analyzed keyword data and provided these strategic recommendations:

{request.csvAnalysis.get('strategy', '')}

**High-Value Target Keywords:** {", ".join(request.csvAnalysis.get('highValueKeywords', []))}
**Low-Competition Opportunities:** {", ".join(request.csvAnalysis.get('lowCompetitionKeywords', []))}

**STRATEGIC DIRECTIVE:**
Use the above analysis to inform your content strategy. Prioritize high-value keywords in prominent positions (headings, early paragraphs, conclusion). Incorporate low-competition keywords naturally to capture additional search traffic. Follow the strategic recommendations when deciding keyword placement and emphasis.

"""

    # Add secondary keywords if provided
    if request.secondaryKeywords and len(request.secondaryKeywords) > 0:
        prompt += f"""
**Secondary Keywords to Incorporate Naturally:**
{", ".join(request.secondaryKeywords)}

These secondary keywords should be woven naturally throughout the article for SEO optimization. Do not force them or make them sound unnatural.

"""

    prompt += f"""**Required Subheadings (incorporate these into the article structure):**
{subheadings_text}

**Content Structure:**

**Introduction (section id="introduction"):**
- Start with engaging hook (DO NOT use "Picture this:")
- Single paragraph capturing the essence
- 40% of sentences must contain transition words
- Vary sentence beginnings to avoid repetition

**Body Sections:**
- Each subheading as <h2> or <h3> with appropriate section id
- Maximum 2 paragraphs per section
- Develop each section thoroughly with depth and value
- Use <ul> bullet points extensively
- Include tables (<table>) where appropriate for data or comparisons
- Suggest image placements: <em>[Insert image of X here]</em>
- Natural keyword integration without over-optimization

**Conclusion (section id="conclusion"):**
- Summarize key insights
- Include compelling call to action
- Reference facility by name

**FAQ Section (section id="faqs"):**
- Exactly 5 relevant questions
- Each FAQ in <div class="faq-item"> container
- Format: <h3>Q: Question</h3> <p><strong>A:</strong> Answer</p>

**CTA Examples Section (section id="cta-examples"):**
- Provide 10 call-to-action examples
- Each in <div class="cta-option"> container
- Format: <h3>Option X:</h3> <p>Two sentence CTA</p>

**References Section (section id="references"):**
- <ol> ordered list with <li id="refX"> for each source
- Format: Author/Organization. (Year). Title. - <a href="URL">URL</a>
- Match this example format exactly

**Writing Guidelines:**
1. Use second person ("you") for relatability
2. Use American English
3. Keep paragraphs SHORT (2-3 sentences max)
4. Use bullet points and numbered lists frequently
5. Include inline citations as superscript: <sup><a href="#ref1">[1]</a></sup>
6. Place <em>[Insert image of X]</em> where images would enhance content
7. NO repetitive sentence beginnings

**Mandatory Sentence Structure:**
- 40% of sentences MUST contain transition words (Moreover, Furthermore, Consequently, etc.)
- 25% of sentences cannot exceed 20 words
- Vary sentence beginnings - no repetition
- Average 15-18 words per sentence
- Maximum 2 paragraphs per section

**Mandatory Keyword Usage:**
- Focus keyword "{request.focusKeyword}" appears naturally throughout
- Target 2% keyword density
- Place in: title, introduction, 2-3 headings, conclusion
- Distribute naturally in body sections

**CRITICAL OUTPUT REQUIREMENTS:**

YOU MUST BEGIN YOUR RESPONSE WITH: <article>
YOU MUST END YOUR RESPONSE WITH: </article>

Your response must contain ONLY the article content. DO NOT include <!DOCTYPE html>, <html>, <head>, or <body> tags.
DO NOT include any text, explanations, or notes before <article> or after </article>.

**EXACT HTML STRUCTURE REQUIRED:**

<article>
    <header>
        <h1>{request.title}</h1>
        <div class="meta-description">
            <h2>Meta Description</h2>
            <p>[Your compelling meta description - 155 characters maximum]</p>
        </div>
    </header>

    <section id="introduction">
        <h2>Introduction</h2>
            <p>[Your introduction paragraph with engaging hook]</p>
        </section>

        <section id="understanding-topic">
            <h2>[Section Title Using Subheading]</h2>
            <p>[Content with <sup><a href="#ref1">[1]</a></sup> inline citations]</p>
            <ul>
                <li>[Bullet point]</li>
            </ul>
            <p><em>[Insert image of relevant visual here]</em></p>
        </section>

        [Additional body sections with proper IDs and structure...]

        <section id="faqs">
            <h2>Frequently Asked Questions</h2>
            <div class="faq-item">
                <h3>Q: [Question]?</h3>
                <p><strong>A:</strong> [Answer]</p>
            </div>
            <div class="faq-item">
                <h3>Q: [Question]?</h3>
                <p><strong>A:</strong> [Answer]</p>
            </div>
            <div class="faq-item">
                <h3>Q: [Question]?</h3>
                <p><strong>A:</strong> [Answer]</p>
            </div>
            <div class="faq-item">
                <h3>Q: [Question]?</h3>
                <p><strong>A:</strong> [Answer]</p>
            </div>
            <div class="faq-item">
                <h3>Q: [Question]?</h3>
                <p><strong>A:</strong> [Answer]</p>
            </div>
        </section>

        <section id="conclusion">
            <h2>Conclusion</h2>
            <p>[Conclusion paragraph with facility name and call to action]</p>
        </section>

        <section id="references">
            <h2>References</h2>
            <ol>
                <li id="ref1">Author/Organization. (Year). Title. - <a href="URL">URL</a></li>
                <li id="ref2">Author/Organization. (Year). Title. - <a href="URL">URL</a></li>
                <li id="ref3">Author/Organization. (Year). Title. - <a href="URL">URL</a></li>
            </ol>
        </section>

        <section id="cta-examples">
            <h2>10 Call-to-Action Button Examples</h2>
            <div class="cta-option">
                <h3>Option 1: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 2: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 3: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 4: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 5: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 6: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 7: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 8: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 9: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
            <div class="cta-option">
                <h3>Option 10: [Title]</h3>
                <p>[Two sentence CTA]</p>
            </div>
        </section>
</article>

**ABSOLUTE REQUIREMENTS - FAILURE TO FOLLOW WILL RESULT IN REJECTION:**
1. Your response MUST start with <article> as the very first characters
2. Your response MUST end with </article> as the very last characters
3. DO NOT include ANY text, explanations, or notes before <article> or after </article>
4. DO NOT include <!DOCTYPE html>, <html>, <head>, or <body> tags
5. DO NOT use markdown formatting - output pure HTML only
6. Every <section> MUST have an id attribute
7. Include meta description section in header with class="meta-description"
8. All section headings must use <h2> tags (not just plain text)
9. All citations MUST use format: <sup><a href="#ref1">[1]</a></sup>
10. All image placeholders MUST use format: <em>[Insert image of X]</em>
11. EXACTLY 5 FAQ items in <div class="faq-item"> containers
12. EXACTLY 10 CTA options in <div class="cta-option"> containers
13. All paragraphs MUST be wrapped in <p> tags
14. All bullet lists MUST use <ul> and <li> tags
15. DO NOT include word count, metadata, or any text after </article>"""

    return prompt
