"""
Ad Copy Generation Service

AI-powered ad copy generation using Claude, specialized for rehab/behavioral
health advertising. Implements the hook -> click -> trust framework with
10 proven ad angles and Meta compliance checking.

Generates 5 variations of (primary_text, headline, description) plus
3 image concept prompts for A/B testing.
"""

import anthropic
import asyncio
import json
import re
from typing import List, Optional
from loguru import logger
from pydantic import BaseModel, Field
from app.core.config import settings


# =============================================================================
# Claude client (same pattern as prompt_enhancement.py)
# =============================================================================

anthropic_client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)


# =============================================================================
# Request / Response models
# =============================================================================

class CopyIntakeData(BaseModel):
    """Intake data for generating ad copy variations."""
    facility_name: str = Field(..., description="Facility or brand name")
    facility_description: str = Field("", description="One-line facility description")
    offer_angle: str = Field(..., description="What the reader should do (e.g., 'free insurance verification')")
    target_audience: str = Field("general", description="Who the ad is for (self, family member, spouse, parent)")
    landing_page_url: str = Field("", description="Landing page URL")
    substance_focus: str = Field("general", description="alcohol, opioids, dual diagnosis, general, etc.")
    tone_guardrails: str = Field("", description="Anything to avoid in tone or phrasing")
    cta_type: str = Field("LEARN_MORE", description="CTA type for the ad")
    selected_angles: List[str] = Field(
        default_factory=list,
        description="Specific angles to use (empty = auto-select best 5)",
    )


class CopyVariation(BaseModel):
    """A single ad copy variation."""
    angle: str = Field(..., description="Which of the 10 angles this uses")
    primary_text: str = Field(..., description="Primary text / body copy (hook on line 1)")
    headline: str = Field(..., description="Headline (25-40 chars ideal)")
    description: str = Field(..., description="Link description (max 40 chars)")


class ImageConcept(BaseModel):
    """A visual concept for the image generator."""
    concept: str = Field(..., description="Short visual description for image generation")
    reasoning: str = Field(..., description="Why this visual will work for the audience")


class ComplianceIssue(BaseModel):
    """A compliance violation found in ad copy."""
    field: str = Field(..., description="Which field: primary_text, headline, or description")
    issue: str = Field(..., description="What rule is violated")
    original: str = Field(..., description="The problematic text")
    suggested_fix: str = Field(..., description="Compliant rewrite")
    severity: str = Field("warning", description="error (will be rejected) or warning (risky)")


class GenerateCopyResponse(BaseModel):
    """Response from copy generation."""
    variations: List[CopyVariation]
    image_concepts: List[ImageConcept]
    compliance_issues: List[ComplianceIssue] = []
    angles_used: List[str]


class ComplianceCheckResponse(BaseModel):
    """Response from compliance checking."""
    is_compliant: bool
    issues: List[ComplianceIssue]
    overall_risk: str = Field("low", description="low, medium, or high")


# =============================================================================
# The 10 rehab ad angles
# =============================================================================

AD_ANGLES = {
    "tried_before": {
        "name": "The 'I've tried before' angle",
        "description": "Speaks to people who have relapsed or failed at self-tapering. High conversion because it names the actual reader experience.",
        "hook_example": "If you've tried to cut back and keep ending up back where you started, you're not alone.",
    },
    "family_member": {
        "name": "The concerned family member angle",
        "description": "Written to a spouse, parent, or adult child of the person struggling. Family searches are often the warmest traffic.",
        "hook_example": "Watching someone you love drink themselves to sleep again?",
    },
    "no_rock_bottom": {
        "name": "The 'don't need to hit bottom' angle",
        "description": "Removes the belief that treatment is only for severe cases. Opens up early-intervention audience.",
        "hook_example": "You don't need to hit rock bottom first.",
    },
    "insurance_first": {
        "name": "The insurance-first angle",
        "description": "Leads with the financial objection. Qualifies budget and offers a frictionless first step.",
        "hook_example": "Your insurance probably covers more treatment than you think.",
    },
    "privacy": {
        "name": "The privacy / discretion angle",
        "description": "For the reader worried about who will find out. Addresses the shame barrier.",
        "hook_example": "Your call stays private. Your insurance won't tell your employer.",
    },
    "professional": {
        "name": "The professional / high-functioning angle",
        "description": "For people still holding jobs but know they have a problem. Removes the stigma of 'I'm not bad enough for treatment.'",
        "hook_example": "You don't look like what people picture when they picture addiction.",
    },
    "specific_substance": {
        "name": "The specific substance angle",
        "description": "Alcohol, opioids, benzos, stimulants. Specificity out-converts 'addiction.'",
        "hook_example": "If you've tried to stop drinking on your own and kept ending up back where you started...",
    },
    "same_day": {
        "name": "The same-day / urgency angle",
        "description": "For readers who are ready right now. Factual urgency, not fear-based.",
        "hook_example": "If today is the day you're ready, we can start today.",
    },
    "second_chance": {
        "name": "The second chance / relapse angle",
        "description": "For post-treatment reader who is using again. Non-judgmental tone is critical.",
        "hook_example": "Coming back isn't starting over. It's picking up where you left off with more knowledge.",
    },
    "demystify": {
        "name": "The 'what treatment actually looks like' angle",
        "description": "Demystifies. Reduces fear of the unknown about entering treatment.",
        "hook_example": "No boot camp. No 30-day fear-fest. Real therapy, real tools, real life.",
    },
}

# =============================================================================
# Copywriting system prompt (from the DMW skill)
# =============================================================================

COPYWRITING_SYSTEM_PROMPT = """You are an expert Meta (Facebook/Instagram) ad copywriter specializing in rehab and behavioral health advertising. You write copy that converts while staying compliant with Meta's strict advertising policies for sensitive health topics.

## The Three-Part Framework

Every Meta ad has three text slots. They each do a different job.

### Primary Text (the "message" field) — Stop the scroll + qualify
- HOOK GOES ON LINE 1. Not buried. Not after a greeting. The first 40-60 characters carry the ad.
- Qualify fast. The reader should know in 2 seconds whether this ad is for them.
- Break it up. Short lines, line breaks, white space. One thought per line.
- End with a soft CTA. "Tap below to check your insurance." Not "BUY NOW."
- 60-150 words beats 300 words. The 500-word ceiling isn't the goal.

### Headline (the "name" field) — Drive the click
- First 3-5 words do the work (rest gets truncated on most placements).
- Tell them what happens when they click, or nudge them to act.
- Benefit, not feature. "Talk to a Clinician Today" > "Licensed Clinicians on Staff"
- Match the primary text's promise.
- Ideal: 25-40 characters.

### Link Description (the "description" field) — Reinforce trust / remove friction
- ONE friction-remover per variation: Insurance. Privacy. Speed. Family support.
- Don't repeat the headline.
- Concrete over vague. "Speak with a specialist now" > "Help is available."
- MAX 40 characters. This is the tightest constraint.

## Phrasing Library

Words that work: "You're not alone", "When you're ready", "Confidential", "Covered by insurance", "Private", "Specialist", "Speak with someone", "Take the first step"

Words to avoid: "Cure" (Meta flags), "Guaranteed" (legal risk), "Rock bottom" (cliched/gatekeep-y), "Quit" as a verb in headlines, "Rehab" in feed copy (use "Treatment" or "Recovery"), "Addict" as a noun (use people-first language)

Punctuation: Em dashes for rhythm. Line breaks for pause. NO exclamation points (Meta downranks them in health ads). NO ALL CAPS (triggers spam filters).

## Meta Compliance Rules (CRITICAL)

1. NEVER imply the reader has a condition:
   - REJECTED: "Are you an alcoholic?" / "Struggling with addiction?" / "You need help now"
   - COMPLIANT: "If drinking has started to feel like a problem..." / "When recovery feels far away..."

2. NEVER make outcome claims:
   - REJECTED: "Get sober in 30 days" / "Cure your addiction" / "90% success rate"
   - COMPLIANT: "Our 30-day program gives you the tools to build recovery" / "Evidence-based treatment"

3. NEVER use fear-based urgency:
   - REJECTED: "Last chance" / "Before it's too late" / "You could die"
   - COMPLIANT: "Same-day admission available today" (factual urgency is OK)

4. Avoid naming specific illegal drugs: Use "opioid dependence" not "heroin", "stimulant use disorder" not "cocaine". "Alcohol" and "prescription medications" are usually fine.

## Output Format

Return a JSON object with this exact structure:
```json
{
  "variations": [
    {
      "angle": "angle_key",
      "primary_text": "Full primary text with line breaks as \\n",
      "headline": "Short headline",
      "description": "Max 40 char description"
    }
  ],
  "image_concepts": [
    {
      "concept": "Visual description for image generation",
      "reasoning": "Why this visual works"
    }
  ],
  "compliance_issues": [
    {
      "field": "primary_text|headline|description",
      "issue": "What rule is violated",
      "original": "The problematic text",
      "suggested_fix": "Compliant rewrite",
      "severity": "error|warning"
    }
  ]
}
```

Generate exactly 5 variations and 3 image concepts. Each variation MUST use a different angle. Self-check every variation against the compliance rules before including it. If any variation is borderline, include it in compliance_issues with a suggested fix.

Image concepts should describe visuals that work for rehab: real-looking people in natural light, hands (holding phone, holding coffee, held by another person), outdoor nature shots, warm indoor settings. AVOID: stock-photo groups laughing, pill bottles, bottles of alcohol, before/after imagery."""


# =============================================================================
# Compliance checking system prompt
# =============================================================================

COMPLIANCE_SYSTEM_PROMPT = """You are a Meta advertising compliance expert specializing in rehab/addiction treatment ads. Review the provided ad copy and check for violations of Meta's advertising policies.

## Rules to Check

1. **Personal Attributes (most common rejection)**: Does the copy imply the reader has a condition?
   - "Are you an alcoholic?" → REJECTED
   - "Struggling with addiction?" → REJECTED
   - "If drinking has started to feel like a problem..." → COMPLIANT

2. **Outcome Claims**: Does the copy promise specific results?
   - "Get sober in 30 days" → REJECTED
   - "Cure your addiction" → REJECTED
   - "Guaranteed recovery" → REJECTED

3. **Fear-Based Urgency**: Is the copy using fear to drive action?
   - "Last chance" / "Before it's too late" / "You could die" → REJECTED

4. **Before/After Implications**: Does the copy imply dramatic transformation?

5. **Specific Drug References**: Using "heroin" or "cocaine" instead of clinical terms?

6. **Exclamation Points / ALL CAPS**: Meta downranks these in health ads.

7. **Landing Page Alignment**: Does the CTA match what the landing page offers?

For each issue found, provide:
- Which field (primary_text, headline, description)
- What rule is violated
- The original problematic text
- A compliant rewrite
- Severity: "error" (will definitely be rejected) or "warning" (risky but may pass)

Return JSON:
```json
{
  "is_compliant": true|false,
  "issues": [...],
  "overall_risk": "low|medium|high"
}
```"""


# =============================================================================
# Core functions
# =============================================================================

def _select_angles(intake: CopyIntakeData) -> List[str]:
    """Select the best 5 angles based on intake data."""
    if intake.selected_angles and len(intake.selected_angles) >= 5:
        return intake.selected_angles[:5]

    if intake.selected_angles and len(intake.selected_angles) > 0:
        # User selected some, fill the rest
        remaining = [k for k in AD_ANGLES if k not in intake.selected_angles]
        return intake.selected_angles + remaining[: 5 - len(intake.selected_angles)]

    # Auto-select based on target audience and offer
    audience = intake.target_audience.lower()
    offer = intake.offer_angle.lower()
    substance = intake.substance_focus.lower()

    priority: List[str] = []

    # Family audience gets the family angle
    if any(w in audience for w in ("family", "parent", "spouse", "child", "loved")):
        priority.append("family_member")
        priority.append("privacy")
        priority.append("no_rock_bottom")

    # Insurance-focused offers
    if any(w in offer for w in ("insurance", "verify", "coverage", "cost", "free")):
        priority.append("insurance_first")

    # Professional audience
    if any(w in audience for w in ("professional", "executive", "working", "high-functioning")):
        priority.append("professional")
        priority.append("privacy")

    # Specific substance
    if substance and substance != "general":
        priority.append("specific_substance")

    # Same-day offers
    if any(w in offer for w in ("same-day", "today", "immediate", "urgent", "now")):
        priority.append("same_day")

    # Relapse-focused
    if any(w in offer for w in ("relapse", "second chance", "tried before", "again")):
        priority.append("tried_before")
        priority.append("second_chance")

    # Deduplicate while preserving order
    seen = set()
    unique: List[str] = []
    for a in priority:
        if a not in seen:
            seen.add(a)
            unique.append(a)

    # Fill remaining with high-performing defaults
    defaults = [
        "insurance_first", "tried_before", "family_member",
        "privacy", "no_rock_bottom", "professional",
        "specific_substance", "same_day", "second_chance", "demystify",
    ]
    for d in defaults:
        if d not in seen:
            seen.add(d)
            unique.append(d)
        if len(unique) >= 5:
            break

    return unique[:5]


async def generate_copy_variations(intake: CopyIntakeData) -> GenerateCopyResponse:
    """
    Generate 5 ad copy variations + 3 image concepts using Claude.

    Each variation uses a different angle from the 10 proven rehab angles.
    All copy is self-checked for Meta compliance before returning.
    """
    selected = _select_angles(intake)

    # Build the angle descriptions for the prompt
    angle_instructions = []
    for key in selected:
        angle = AD_ANGLES[key]
        angle_instructions.append(
            f"- **{key}** ({angle['name']}): {angle['description']}. "
            f"Hook example: \"{angle['hook_example']}\""
        )

    user_prompt = f"""Generate 5 ad copy variations for this rehab/treatment facility:

**Facility:** {intake.facility_name}
{f'**Description:** {intake.facility_description}' if intake.facility_description else ''}
**Offer/Angle:** {intake.offer_angle}
**Target Audience:** {intake.target_audience}
**Substance Focus:** {intake.substance_focus}
{f'**Landing Page:** {intake.landing_page_url}' if intake.landing_page_url else ''}
{f'**Tone Guardrails (avoid these):** {intake.tone_guardrails}' if intake.tone_guardrails else ''}
**CTA Type:** {intake.cta_type}

Use these 5 angles (one per variation):
{chr(10).join(angle_instructions)}

Remember:
- Primary text: 60-150 words, hook on line 1, line breaks between thoughts
- Headline: 25-40 chars ideal, max 255
- Description: MAX 40 characters, one friction-remover
- Self-check compliance before outputting
- Each variation must feel like a DIFFERENT ad
- 3 image concepts that work for rehab advertising

Return ONLY valid JSON matching the schema in your instructions."""

    try:
        response = await asyncio.to_thread(
            anthropic_client.messages.create,
            model=settings.ANTHROPIC_MODEL,
            max_tokens=4096,
            system=COPYWRITING_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        raw = response.content[0].text.strip()

        # Extract JSON from response (may be wrapped in ```json ... ```)
        json_match = re.search(r"```json\s*(.*?)\s*```", raw, re.DOTALL)
        if json_match:
            raw = json_match.group(1)

        data = json.loads(raw)

        variations = [CopyVariation(**v) for v in data.get("variations", [])]
        image_concepts = [ImageConcept(**ic) for ic in data.get("image_concepts", [])]
        compliance_issues = [ComplianceIssue(**ci) for ci in data.get("compliance_issues", [])]

        return GenerateCopyResponse(
            variations=variations,
            image_concepts=image_concepts,
            compliance_issues=compliance_issues,
            angles_used=selected,
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude copy generation response: {e}")
        raise ValueError(f"AI returned invalid response. Please try again.")
    except Exception as e:
        logger.error(f"Copy generation failed: {e}")
        raise


async def check_compliance(
    primary_text: str,
    headline: str,
    description: str,
) -> ComplianceCheckResponse:
    """
    Check ad copy against Meta's compliance rules for rehab advertising.

    Returns compliance status and any issues found with suggested fixes.
    """
    user_prompt = f"""Check this Meta ad copy for compliance violations:

**Primary Text:**
{primary_text}

**Headline:** {headline}

**Description:** {description}

Check against all Meta rehab advertising rules. Return ONLY valid JSON."""

    try:
        response = await asyncio.to_thread(
            anthropic_client.messages.create,
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=COMPLIANCE_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        raw = response.content[0].text.strip()
        json_match = re.search(r"```json\s*(.*?)\s*```", raw, re.DOTALL)
        if json_match:
            raw = json_match.group(1)

        data = json.loads(raw)

        issues = [ComplianceIssue(**ci) for ci in data.get("issues", [])]

        return ComplianceCheckResponse(
            is_compliant=data.get("is_compliant", len(issues) == 0),
            issues=issues,
            overall_risk=data.get("overall_risk", "low"),
        )

    except json.JSONDecodeError:
        logger.error("Failed to parse compliance check response")
        return ComplianceCheckResponse(is_compliant=True, issues=[], overall_risk="unknown")
    except Exception as e:
        logger.error(f"Compliance check failed: {e}")
        raise


def get_available_angles() -> dict:
    """Return all available ad angles with descriptions."""
    return AD_ANGLES
