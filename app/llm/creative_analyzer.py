"""
Creative Analyzer using Claude Vision for Meta Ads.
Analyzes ad creative effectiveness for behavioral health marketing.
"""

import os
import time
import httpx
from anthropic import Anthropic
from typing import Dict, Optional, List, Any
from loguru import logger

from app.services.s3_meta_media import (
    get_image_with_metadata,
    get_image_base64_by_hash
)
from app.services.token_usage_service import TokenUsageTracker
from app.llm.prompt_security import sanitize_context_data


class CreativeAnalyzer:
    """
    Analyzes Meta ad creatives using Claude Vision for marketing insights.
    Industry context is injected per-organization; falls back to "behavioral health"
    for backwards compatibility.
    """

    def __init__(self, industry: str = "behavioral health"):
        self.client = Anthropic(
            api_key=os.getenv("ANTHROPIC_API_KEY"),
            timeout=httpx.Timeout(25.0, connect=5.0),
        )
        self.model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
        self.industry = industry

    def analyze_creative(
        self,
        s3_path: Optional[str] = None,
        account_id: Optional[str] = None,
        image_hash: Optional[str] = None,
        headline: Optional[str] = None,
        body: Optional[str] = None,
        cta: Optional[str] = None,
        performance_context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Analyze a single ad creative with Claude Vision.

        Args:
            s3_path: Direct S3 path to the image (e.g., "images/123/abc.jpg")
            account_id: Meta ad account ID (used with image_hash)
            image_hash: Image hash from creative (used with account_id)
            headline: Ad headline text
            body: Ad body copy
            cta: Call to action text
            performance_context: Dict with CTR, CPL, leads, etc.

        Returns:
            Analysis dict with scores and recommendations
        """
        # Get image data
        image_data = None
        if s3_path:
            image_data = get_image_with_metadata(s3_path)
        elif account_id and image_hash:
            image_data = get_image_base64_by_hash(account_id, image_hash)

        if not image_data:
            return {
                "error": "Could not retrieve image",
                "s3_path": s3_path,
                "account_id": account_id,
                "image_hash": image_hash
            }

        base64_image, content_type, size = image_data

        # Build context from ad copy and performance
        context_parts = []
        if headline:
            context_parts.append(f"**Headline:** {sanitize_context_data(headline, 'headline')}")
        if body:
            context_parts.append(f"**Body Copy:** {sanitize_context_data(body, 'body')}")
        if cta:
            context_parts.append(f"**Call to Action:** {sanitize_context_data(cta, 'cta')}")
        if performance_context:
            perf_parts = []
            if "ctr" in performance_context:
                perf_parts.append(f"CTR: {performance_context['ctr']:.2f}%")
            if "cpl" in performance_context:
                perf_parts.append(f"CPL: ${performance_context['cpl']:.2f}")
            if "leads" in performance_context:
                perf_parts.append(f"Leads: {performance_context['leads']}")
            if "spend" in performance_context:
                perf_parts.append(f"Spend: ${performance_context['spend']:.2f}")
            if perf_parts:
                context_parts.append(f"**Performance:** {' | '.join(perf_parts)}")

        context = "\n".join(context_parts) if context_parts else "No additional context provided."

        prompt = f"""Analyze this Meta (Facebook/Instagram) ad creative for a {self.industry} facility.

## Ad Context
{context}

## Analysis Required

Please provide a comprehensive analysis:

### 1. Visual Analysis
- Describe the imagery, colors, and overall visual design
- Note the emotional tone conveyed by the visuals
- Identify any people, settings, or symbolic elements

### 2. Message Clarity Score (1-10)
- How clear is the value proposition?
- Is the call to action obvious?
- Rate and explain your score

### 3. Emotional Appeal Score (1-10)
- How well does this ad connect emotionally with the target audience?
- Does it convey hope, urgency, empathy, or other relevant emotions?
- Rate and explain your score

### 4. Brand Safety & Compliance
- Any concerns for healthcare advertising policies?
- Does it avoid stigmatizing language or imagery?
- Meta's special ad category considerations?

### 5. Target Audience Fit
- Who would this ad appeal to most?
- Age range, relationship to addiction (patient vs family), stage of recovery journey

### 6. Improvement Recommendations
Provide 3 specific, actionable suggestions to improve this creative's performance.

Format your response as structured sections with clear headings."""

        start_time = time.time()

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2048,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": content_type,
                                    "data": base64_image
                                }
                            },
                            {
                                "type": "text",
                                "text": prompt
                            }
                        ]
                    }
                ]
            )

            analysis_text = response.content[0].text

            # Track token usage
            TokenUsageTracker.track_usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                model=self.model,
                endpoint="/meta-analyst/creatives/analyze",
                call_type="non_streaming",
                request_type="creative_analysis",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={
                    "account_id": account_id,
                    "image_hash": image_hash,
                    "has_performance_context": performance_context is not None
                }
            )

            return {
                "analysis": analysis_text,
                "image_size_kb": round(size / 1024, 2),
                "s3_path": s3_path or f"images/{account_id}/{image_hash}.*",
                "model": self.model,
                "ad_context": {
                    "headline": headline,
                    "body": body,
                    "cta": cta,
                    "performance": performance_context
                }
            }

        except Exception as e:
            # Track failed API call
            TokenUsageTracker.track_usage(
                input_tokens=0,
                output_tokens=0,
                model=self.model,
                endpoint="/meta-analyst/creatives/analyze",
                call_type="non_streaming",
                request_type="creative_analysis",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={"account_id": account_id, "image_hash": image_hash},
                error=True,
                error_message=str(e)
            )
            logger.error(f"Claude Vision analysis failed: {e}")
            return {
                "error": f"Analysis failed: {str(e)}",
                "s3_path": s3_path,
                "account_id": account_id,
                "image_hash": image_hash
            }

    def compare_creatives(
        self,
        creatives: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Compare multiple creatives and rank them.

        Args:
            creatives: List of dicts with:
                - s3_path or (account_id + image_hash)
                - headline (optional)
                - body (optional)
                - ctr (optional)
                - cpl (optional)
                - leads (optional)

        Returns:
            Comparison analysis with ranking and recommendations
        """
        # Limit to 4 creatives (Claude Vision limit per request)
        creatives = creatives[:4]

        if len(creatives) < 2:
            return {"error": "Need at least 2 creatives to compare"}

        # Build image content blocks
        image_contents = []
        successfully_loaded = 0

        for i, creative in enumerate(creatives):
            # Get image data
            image_data = None
            if creative.get("s3_path"):
                image_data = get_image_with_metadata(creative["s3_path"])
            elif creative.get("account_id") and creative.get("image_hash"):
                image_data = get_image_base64_by_hash(
                    creative["account_id"],
                    creative["image_hash"]
                )

            if image_data:
                base64_image, content_type, _ = image_data
                image_contents.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": content_type,
                        "data": base64_image
                    }
                })

                # Add context label for this creative
                label_parts = [f"**Creative {i+1}**"]
                if creative.get("headline"):
                    label_parts.append(f"Headline: \"{creative['headline']}\"")
                if creative.get("ctr") is not None:
                    label_parts.append(f"CTR: {creative['ctr']:.2f}%")
                if creative.get("cpl") is not None:
                    label_parts.append(f"CPL: ${creative['cpl']:.2f}")
                if creative.get("leads") is not None:
                    label_parts.append(f"Leads: {creative['leads']}")

                image_contents.append({
                    "type": "text",
                    "text": " | ".join(label_parts)
                })
                successfully_loaded += 1
            else:
                logger.warning(f"Could not load creative {i+1}: {creative}")

        if successfully_loaded < 2:
            return {
                "error": f"Could only load {successfully_loaded} images, need at least 2",
                "creatives_requested": len(creatives)
            }

        # Add comparison prompt
        prompt = f"""## Creative Comparison Analysis

Compare these Meta ad creatives for a {self.industry} facility.

### Required Analysis:

#### 1. Ranking (Best to Worst)
Rank the creatives and briefly explain why.

#### 2. Top Performer Analysis
- What specific elements make the best creative effective?
- Visual elements, messaging, emotional appeal

#### 3. Underperformer Analysis
- What are the weaker creatives missing?
- Specific gaps in design, messaging, or appeal

#### 4. A/B Test Hypothesis
Based on the differences, what single element most likely drives the performance gap?

#### 5. Improvement Recommendations
For the lowest-performing creative, provide 3 specific changes to improve it.

Be specific about visual elements, messaging, colors, and emotional appeal. Reference exact details from the images."""

        image_contents.append({"type": "text", "text": prompt})

        start_time = time.time()

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=3000,
                messages=[
                    {
                        "role": "user",
                        "content": image_contents
                    }
                ]
            )

            # Track token usage
            TokenUsageTracker.track_usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                model=self.model,
                endpoint="/meta-analyst/creatives/compare",
                call_type="non_streaming",
                request_type="creative_comparison",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={
                    "creatives_analyzed": successfully_loaded,
                    "creatives_requested": len(creatives)
                }
            )

            return {
                "comparison": response.content[0].text,
                "creatives_analyzed": successfully_loaded,
                "creatives_requested": len(creatives),
                "model": self.model
            }

        except Exception as e:
            # Track failed API call
            TokenUsageTracker.track_usage(
                input_tokens=0,
                output_tokens=0,
                model=self.model,
                endpoint="/meta-analyst/creatives/compare",
                call_type="non_streaming",
                request_type="creative_comparison",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={"creatives_requested": len(creatives)},
                error=True,
                error_message=str(e)
            )
            logger.error(f"Creative comparison failed: {e}")
            return {
                "error": f"Comparison failed: {str(e)}",
                "creatives_requested": len(creatives)
            }

    def quick_score(
        self,
        account_id: str,
        image_hash: str,
        headline: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Quick scoring of a creative without full analysis.
        Returns numerical scores suitable for batch processing.

        Args:
            account_id: Meta ad account ID
            image_hash: Image hash from creative
            headline: Optional headline text

        Returns:
            Dict with numerical scores
        """
        image_data = get_image_base64_by_hash(account_id, image_hash)
        if not image_data:
            return {"error": "Could not retrieve image"}

        base64_image, content_type, size = image_data

        context = f'Headline: "{headline}"' if headline else "No headline provided."

        prompt = f"""Score this Meta ad creative for a {self.industry} facility.

{context}

Provide ONLY a JSON response with these scores (1-10):
{{
    "visual_quality": <score>,
    "message_clarity": <score>,
    "emotional_appeal": <score>,
    "brand_safety": <score>,
    "overall_effectiveness": <score>,
    "brief_note": "<one sentence summary>"
}}"""

        start_time = time.time()

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=256,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": content_type,
                                    "data": base64_image
                                }
                            },
                            {
                                "type": "text",
                                "text": prompt
                            }
                        ]
                    }
                ]
            )

            # Track token usage
            TokenUsageTracker.track_usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                model=self.model,
                endpoint="/meta-analyst/creatives/quick-score",
                call_type="non_streaming",
                request_type="creative_quick_score",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={
                    "account_id": account_id,
                    "image_hash": image_hash,
                    "has_headline": headline is not None
                }
            )

            # Try to parse JSON from response
            response_text = response.content[0].text
            import json

            # Extract JSON from response
            try:
                # Try to find JSON in the response
                json_start = response_text.find('{')
                json_end = response_text.rfind('}') + 1
                if json_start >= 0 and json_end > json_start:
                    json_str = response_text[json_start:json_end]
                    scores = json.loads(json_str)
                    scores["account_id"] = account_id
                    scores["image_hash"] = image_hash
                    return scores
            except json.JSONDecodeError:
                pass

            # Fallback: return raw text
            return {
                "raw_response": response_text,
                "account_id": account_id,
                "image_hash": image_hash,
                "parse_error": "Could not parse JSON scores"
            }

        except Exception as e:
            # Track failed API call
            TokenUsageTracker.track_usage(
                input_tokens=0,
                output_tokens=0,
                model=self.model,
                endpoint="/meta-analyst/creatives/quick-score",
                call_type="non_streaming",
                request_type="creative_quick_score",
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data={"account_id": account_id, "image_hash": image_hash},
                error=True,
                error_message=str(e)
            )
            logger.error(f"Quick score failed: {e}")
            return {
                "error": f"Scoring failed: {str(e)}",
                "account_id": account_id,
                "image_hash": image_hash
            }
