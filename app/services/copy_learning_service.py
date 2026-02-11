"""
Copy Learning Service

ML-powered service that learns from headline and body text performance
to generate optimized ad copy that matches generated images.

This service:
1. Analyzes top-performing headlines and body text from Meta ads
2. Extracts patterns (length, keywords, emotional triggers, structure)
3. Uses Claude to generate new copy optimized for specific images/prompts
4. Tracks performance over time to continuously improve recommendations
"""

from typing import Dict, List, Optional, Tuple
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
import json
import re
import anthropic
import os
from datetime import datetime


class CopyLearningService:
    """
    Service for learning from ad copy performance and generating
    optimized headlines and body text.
    """

    def __init__(self):
        self.anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

        # Copy patterns we track
        self.pattern_categories = {
            "urgency": ["now", "today", "don't wait", "immediate", "24/7", "limited"],
            "hope": ["hope", "recovery", "new", "fresh", "better", "change", "future"],
            "trust": ["expert", "professional", "certified", "licensed", "trusted", "proven"],
            "emotion": ["family", "loved ones", "life", "free", "peace", "strength"],
            "action": ["call", "start", "get", "find", "take", "begin", "discover"],
            "question": ["?", "are you", "do you", "ready", "struggling", "need help"]
        }

    def analyze_copy_performance(
        self,
        account_id: Optional[str] = None,
        days: int = 30
    ) -> Dict:
        """
        Analyze headline and body text performance to identify winning patterns.

        Returns patterns that correlate with lower CPL and higher CTR.
        """
        db = get_unscoped_session()
        try:
            where_clause = "WHERE i.date >= CURRENT_DATE - :days"
            params = {"days": days}

            if account_id:
                where_clause += " AND i.account_id = :account_id"
                params["account_id"] = account_id

            # Get copy performance data
            query = f"""
                WITH copy_performance AS (
                    SELECT
                        c.headline,
                        c.body,
                        c.cta_type,
                        SUM(i.impressions) as impressions,
                        SUM(i.clicks) as clicks,
                        SUM(i.spend) as spend,
                        SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(i.actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead', 'offline_conversion.lead')
                                ), 0
                            )
                        ) as leads,
                        CASE WHEN SUM(i.impressions) > 0
                            THEN SUM(i.clicks)::float / SUM(i.impressions)
                            ELSE 0 END as ctr
                    FROM meta_ads_insights_daily i
                    JOIN meta_ads_ads a ON i.ad_id = a.ad_id
                    JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                    {where_clause}
                    AND c.headline IS NOT NULL
                    AND (i.actions IS NULL OR jsonb_typeof(i.actions) = 'array')
                    GROUP BY c.headline, c.body, c.cta_type
                    HAVING SUM(i.impressions) >= 100
                )
                SELECT
                    headline,
                    body,
                    cta_type,
                    impressions,
                    clicks,
                    spend,
                    leads,
                    ctr,
                    CASE WHEN leads > 0 THEN spend / leads ELSE NULL END as cpl
                FROM copy_performance
                ORDER BY cpl ASC NULLS LAST, ctr DESC
                LIMIT 50
            """

            results = db.execute(text(query), params).fetchall()

            # Analyze top performers vs average
            top_performers = []
            all_headlines = []
            all_bodies = []

            for row in results:
                headline = row[0] or ""
                body = row[1] or ""
                cta = row[2]
                impressions = int(row[3]) if row[3] else 0
                clicks = int(row[4]) if row[4] else 0
                spend = float(row[5]) if row[5] else 0
                leads = int(row[6]) if row[6] else 0
                ctr = float(row[7]) if row[7] else 0
                cpl = float(row[8]) if row[8] else None

                all_headlines.append(headline)
                all_bodies.append(body)

                if leads > 0:  # Only include ads that generated leads
                    top_performers.append({
                        "headline": headline,
                        "body": body,  # Store full body for analysis
                        "body_preview": body[:200] if body else "",  # Preview for display
                        "body_length": len(body) if body else 0,
                        "cta_type": cta,
                        "cpl": round(cpl, 2) if cpl else None,
                        "ctr": round(ctr * 100, 2),
                        "leads": leads,
                        "spend": round(spend, 2)
                    })

            # Extract patterns from top performers
            headline_patterns = self._extract_copy_patterns(
                [p["headline"] for p in top_performers[:20]],
                "headline"
            )
            body_patterns = self._extract_copy_patterns(
                [p["body"] for p in top_performers[:20] if p["body"]],
                "body"
            )

            # Calculate optimal characteristics
            optimal_headline_length = self._calculate_optimal_length(
                [(p["headline"], p["cpl"]) for p in top_performers if p["cpl"]]
            )
            optimal_body_length = self._calculate_optimal_length(
                [(p["body"], p["cpl"]) for p in top_performers if p["cpl"] and p["body"]]
            )

            return {
                "status": "success",
                "account_id": account_id,
                "analysis_period_days": days,
                "sample_size": len(top_performers),
                "top_performing_copy": top_performers[:10],
                "headline_patterns": headline_patterns,
                "body_patterns": body_patterns,
                "optimal_characteristics": {
                    "headline": {
                        "recommended_length": optimal_headline_length,
                        "top_keywords": headline_patterns.get("top_keywords", []),
                        "winning_structures": headline_patterns.get("structures", [])
                    },
                    "body": {
                        "recommended_length": optimal_body_length,
                        "top_keywords": body_patterns.get("top_keywords", []),
                        "winning_openings": body_patterns.get("openings", [])
                    }
                },
                "recommendations": self._generate_copy_recommendations(
                    headline_patterns, body_patterns, top_performers
                )
            }

        except Exception as e:
            logger.error(f"Error analyzing copy performance: {e}")
            return {
                "status": "error",
                "error": str(e),
                "top_performing_copy": [],
                "headline_patterns": {},
                "body_patterns": {}
            }
        finally:
            db.close()

    def _extract_copy_patterns(self, texts: List[str], copy_type: str) -> Dict:
        """Extract patterns from a list of copy texts."""
        if not texts:
            return {}

        # Pattern frequency analysis
        pattern_counts = {cat: 0 for cat in self.pattern_categories}
        word_frequency = {}
        lengths = []
        structures = []
        openings = []  # Track opening patterns for body text
        sentence_counts = []
        has_cta_ending = 0
        has_benefit_lead = 0
        has_social_proof = 0
        has_empathy = 0

        for text in texts:
            if not text:
                continue

            text_lower = text.lower()
            lengths.append(len(text))

            # Count sentences
            sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
            sentence_counts.append(len(sentences))

            # Count pattern categories
            for category, keywords in self.pattern_categories.items():
                if any(kw in text_lower for kw in keywords):
                    pattern_counts[category] += 1

            # Word frequency (exclude common words)
            stop_words = {"the", "a", "an", "is", "are", "to", "for", "and", "or", "in", "on", "at", "of", "with", "your", "you", "we", "our", "can", "will", "have", "been", "this", "that"}
            words = re.findall(r'\b\w+\b', text_lower)
            for word in words:
                if word not in stop_words and len(word) > 2:
                    word_frequency[word] = word_frequency.get(word, 0) + 1

            # Detect structure patterns
            if text.endswith("?"):
                structures.append("question")
            elif text.startswith(("Get", "Call", "Start", "Find", "Take")):
                structures.append("action_start")
            elif "your" in text_lower or "you" in text_lower:
                structures.append("direct_address")
            elif any(num in text for num in ["24/7", "100%", "#1"]):
                structures.append("numbers")

            # Body-specific analysis
            if copy_type == "body":
                # Opening pattern analysis (first sentence)
                first_sentence = sentences[0] if sentences else ""
                first_lower = first_sentence.lower()

                if first_sentence.endswith("?"):
                    openings.append("question_hook")
                elif any(w in first_lower for w in ["struggling", "tired", "ready", "looking for"]):
                    openings.append("empathy_hook")
                    has_empathy += 1
                elif any(w in first_lower for w in ["get", "take", "start", "discover"]):
                    openings.append("action_hook")
                elif any(w in first_lower for w in ["we", "our team", "our experts"]):
                    openings.append("credibility_hook")
                elif any(w in first_lower for w in ["you deserve", "you can", "your life"]):
                    openings.append("benefit_hook")
                    has_benefit_lead += 1

                # Check for CTA at the end
                last_sentence = sentences[-1].lower() if sentences else ""
                if any(w in last_sentence for w in ["call", "contact", "reach out", "get started", "learn more", "click", "schedule"]):
                    has_cta_ending += 1

                # Check for social proof
                if any(w in text_lower for w in ["thousands", "clients", "families", "success", "trusted", "proven", "years of"]):
                    has_social_proof += 1

        # Calculate percentages
        total = len(texts)
        pattern_percentages = {
            cat: round(count / total * 100, 1)
            for cat, count in pattern_counts.items()
        }

        # Top keywords
        top_keywords = sorted(
            word_frequency.items(),
            key=lambda x: x[1],
            reverse=True
        )[:15]

        # Structure distribution
        structure_counts = {}
        for s in structures:
            structure_counts[s] = structure_counts.get(s, 0) + 1

        # Opening distribution for body text
        opening_counts = {}
        for o in openings:
            opening_counts[o] = opening_counts.get(o, 0) + 1

        result = {
            "pattern_categories": pattern_percentages,
            "top_keywords": [kw[0] for kw in top_keywords],
            "avg_length": round(sum(lengths) / len(lengths)) if lengths else 0,
            "length_range": {
                "min": min(lengths) if lengths else 0,
                "max": max(lengths) if lengths else 0
            },
            "structures": list(structure_counts.keys()),
            "dominant_patterns": [
                cat for cat, pct in sorted(
                    pattern_percentages.items(),
                    key=lambda x: x[1],
                    reverse=True
                )[:3] if pct > 30
            ]
        }

        # Add body-specific analysis
        if copy_type == "body" and total > 0:
            result["body_analysis"] = {
                "avg_sentences": round(sum(sentence_counts) / len(sentence_counts), 1) if sentence_counts else 0,
                "opening_patterns": opening_counts,
                "top_opening": max(opening_counts, key=opening_counts.get) if opening_counts else "unknown",
                "pct_with_cta_ending": round(has_cta_ending / total * 100, 1),
                "pct_with_benefit_lead": round(has_benefit_lead / total * 100, 1),
                "pct_with_social_proof": round(has_social_proof / total * 100, 1),
                "pct_with_empathy": round(has_empathy / total * 100, 1),
                "winning_formula": self._determine_body_formula(
                    has_empathy, has_benefit_lead, has_cta_ending, has_social_proof, total
                )
            }

        return result

    def _determine_body_formula(
        self,
        empathy_count: int,
        benefit_count: int,
        cta_count: int,
        social_proof_count: int,
        total: int
    ) -> str:
        """Determine the winning body text formula based on patterns."""
        if total == 0:
            return "Not enough data"

        empathy_pct = empathy_count / total * 100
        benefit_pct = benefit_count / total * 100
        cta_pct = cta_count / total * 100

        # Determine primary formula
        if empathy_pct > 50 and cta_pct > 60:
            return "Empathy Hook → Support → CTA"
        elif benefit_pct > 50 and cta_pct > 60:
            return "Benefit Lead → Details → CTA"
        elif cta_pct > 70:
            return "Direct → Value Prop → Strong CTA"
        elif empathy_pct > 40:
            return "Empathy → Solution → Soft CTA"
        else:
            return "Mixed approach - test variations"

    def _calculate_optimal_length(self, text_performance: List[Tuple[str, float]]) -> Dict:
        """Calculate optimal text length based on CPL correlation."""
        if not text_performance:
            return {"chars": 50, "words": 8}

        # Group by length ranges and find best CPL
        length_buckets = {
            "short": {"range": (0, 50), "cpls": []},
            "medium": {"range": (51, 100), "cpls": []},
            "long": {"range": (101, 200), "cpls": []},
            "very_long": {"range": (201, 500), "cpls": []}
        }

        for text, cpl in text_performance:
            if not text or not cpl:
                continue
            length = len(text)
            for bucket_name, bucket in length_buckets.items():
                if bucket["range"][0] <= length <= bucket["range"][1]:
                    bucket["cpls"].append(cpl)
                    break

        # Find best performing length bucket
        best_bucket = None
        best_avg_cpl = float('inf')

        for bucket_name, bucket in length_buckets.items():
            if bucket["cpls"]:
                avg_cpl = sum(bucket["cpls"]) / len(bucket["cpls"])
                if avg_cpl < best_avg_cpl:
                    best_avg_cpl = avg_cpl
                    best_bucket = bucket_name

        # Return recommendation
        recommendations = {
            "short": {"chars": 40, "words": 6},
            "medium": {"chars": 75, "words": 12},
            "long": {"chars": 150, "words": 25},
            "very_long": {"chars": 250, "words": 40}
        }

        return recommendations.get(best_bucket, {"chars": 60, "words": 10})

    def _generate_copy_recommendations(
        self,
        headline_patterns: Dict,
        body_patterns: Dict,
        top_performers: List[Dict]
    ) -> Dict:
        """Generate actionable copy recommendations."""
        recommendations = {
            "headline": [],
            "body": [],
            "general": []
        }

        # Headline recommendations
        h_patterns = headline_patterns.get("dominant_patterns", [])
        if "action" in h_patterns:
            recommendations["headline"].append("Start with action verbs (Call, Get, Start, Find)")
        if "urgency" in h_patterns:
            recommendations["headline"].append("Include urgency words (Now, Today, 24/7)")
        if "hope" in h_patterns:
            recommendations["headline"].append("Use hopeful language (Recovery, New Beginning, Better)")
        if "question" in headline_patterns.get("structures", []):
            recommendations["headline"].append("Questions perform well - try 'Ready for Change?'")

        h_length = headline_patterns.get("avg_length", 50)
        recommendations["headline"].append(f"Optimal headline length: {h_length-10} to {h_length+10} characters")

        # Body recommendations
        b_patterns = body_patterns.get("dominant_patterns", [])
        body_analysis = body_patterns.get("body_analysis", {})

        if "trust" in b_patterns:
            recommendations["body"].append("Emphasize expertise and credentials")
        if "emotion" in b_patterns:
            recommendations["body"].append("Include emotional triggers (family, freedom, peace)")

        b_length = body_patterns.get("avg_length", 100)
        recommendations["body"].append(f"Optimal body length: {b_length-20} to {b_length+30} characters")

        # Body-specific insights
        if body_analysis:
            avg_sentences = body_analysis.get("avg_sentences", 2)
            recommendations["body"].append(f"Optimal sentence count: {max(1, int(avg_sentences)-1)} to {int(avg_sentences)+1} sentences")

            top_opening = body_analysis.get("top_opening", "")
            opening_map = {
                "empathy_hook": "Start with empathy: 'Struggling with...' or 'Ready for change?'",
                "question_hook": "Start with a question to engage the reader",
                "action_hook": "Start with action: 'Get the help you deserve'",
                "benefit_hook": "Start with benefit: 'You deserve a better life'",
                "credibility_hook": "Start with credibility: 'Our expert team...'"
            }
            if top_opening in opening_map:
                recommendations["body"].append(opening_map[top_opening])

            if body_analysis.get("pct_with_cta_ending", 0) > 50:
                recommendations["body"].append("End with a clear CTA (your top performers do)")

            winning_formula = body_analysis.get("winning_formula", "")
            if winning_formula and "Not enough" not in winning_formula:
                recommendations["body"].append(f"Winning formula: {winning_formula}")

        # General recommendations from top performers
        if top_performers:
            best_cta = top_performers[0].get("cta_type", "CALL_NOW")
            recommendations["general"].append(f"Best performing CTA: {best_cta}")

            top_keywords = headline_patterns.get("top_keywords", [])[:5]
            if top_keywords:
                recommendations["general"].append(f"Top converting keywords: {', '.join(top_keywords)}")

        return recommendations

    async def generate_copy_for_image(
        self,
        image_prompt: str,
        account_id: Optional[str] = None,
        style: str = "professional"
    ) -> Dict:
        """
        Generate optimized headline and body text for a specific image prompt.
        Uses learned patterns to create copy that matches the visual.
        """
        # Get learned patterns
        patterns = self.analyze_copy_performance(account_id, days=30)

        # Build context from learned patterns
        headline_guidance = ""
        body_guidance = ""

        if patterns.get("status") == "success":
            h_chars = patterns.get("optimal_characteristics", {}).get("headline", {})
            b_chars = patterns.get("optimal_characteristics", {}).get("body", {})

            headline_guidance = f"""
Based on analyzing your top-performing ads:
- Optimal headline length: {h_chars.get('recommended_length', {}).get('chars', 50)} characters
- Top performing keywords: {', '.join(h_chars.get('top_keywords', ['recovery', 'help', 'call'])[:5])}
- Winning structures: {', '.join(h_chars.get('winning_structures', ['action_start', 'direct_address']))}
"""
            body_guidance = f"""
For the body/primary text:
- Optimal length: {b_chars.get('recommended_length', {}).get('chars', 100)} characters
- Top keywords: {', '.join(b_chars.get('top_keywords', ['treatment', 'recovery', 'support'])[:5])}
"""
            # Include top performing examples
            top_examples = patterns.get("top_performing_copy", [])[:3]
            if top_examples:
                headline_guidance += "\nTop performing headline examples:\n"
                for ex in top_examples:
                    headline_guidance += f'- "{ex["headline"]}" (CPL: ${ex.get("cpl", "N/A")})\n'

        # Use Claude to generate optimized copy
        system_prompt = f"""You are an expert ad copywriter specializing in healthcare and addiction treatment advertising.

You create compelling, compliant ad copy that drives conversions while maintaining sensitivity to the subject matter.

{headline_guidance}

{body_guidance}

IMPORTANT GUIDELINES:
1. Headlines should be SHORT (3-7 words max) - Meta penalizes long text
2. Use emotional triggers but stay professional
3. Include a clear value proposition
4. Body text should expand on the headline promise
5. Avoid sensationalism - maintain dignity
6. Focus on hope, help, and transformation
7. Ensure copy matches the visual described in the prompt

Output format:
```json
{{
    "headline": "Your headline here",
    "body": "Your body/primary text here (1-2 sentences)",
    "cta_suggestion": "Call Now",
    "emotional_hook": "hope|trust|urgency|family",
    "reasoning": "Brief explanation of why this copy works"
}}
```"""

        user_prompt = f"""Generate optimized ad copy for this image:

Image Description: {image_prompt}

Style: {style}

Create a headline and body text that:
1. Matches the visual mood and content
2. Incorporates winning patterns from top-performing ads
3. Is appropriate for Meta/Facebook advertising
4. Drives action while being empathetic"""

        try:
            response = self.anthropic_client.messages.create(
                model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929"),
                max_tokens=1024,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}]
            )

            response_text = response.content[0].text

            # Extract JSON
            json_match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
            if json_match:
                copy_data = json.loads(json_match.group(1))
                return {
                    "status": "success",
                    "headline": copy_data.get("headline", ""),
                    "body": copy_data.get("body", ""),
                    "cta_suggestion": copy_data.get("cta_suggestion", "Call Now"),
                    "emotional_hook": copy_data.get("emotional_hook", ""),
                    "reasoning": copy_data.get("reasoning", ""),
                    "patterns_used": patterns.get("status") == "success",
                    "account_optimized": account_id is not None
                }
            else:
                # Fallback parsing
                return {
                    "status": "success",
                    "headline": "Your Recovery Starts Today",
                    "body": "Get the help you deserve. Our caring team is ready to guide you toward a brighter future.",
                    "cta_suggestion": "Call Now",
                    "raw_response": response_text
                }

        except Exception as e:
            logger.error(f"Error generating copy: {e}")
            return {
                "status": "error",
                "error": str(e),
                "headline": "Start Your Journey Today",
                "body": "Expert care and support when you need it most."
            }

    def get_copy_variations(
        self,
        base_headline: str,
        base_body: str,
        account_id: Optional[str] = None,
        count: int = 3
    ) -> List[Dict]:
        """
        Generate variations of existing copy based on learned patterns.
        Useful for A/B testing.
        """
        patterns = self.analyze_copy_performance(account_id, days=30)

        variations = []

        # Get pattern suggestions
        h_patterns = patterns.get("headline_patterns", {})
        dominant = h_patterns.get("dominant_patterns", ["action", "hope"])

        variation_styles = [
            {"focus": "urgency", "modifier": "Add urgency"},
            {"focus": "question", "modifier": "Convert to question"},
            {"focus": "action", "modifier": "Start with action verb"},
            {"focus": "emotion", "modifier": "Add emotional hook"},
            {"focus": "short", "modifier": "Shorten for impact"}
        ]

        for i, style in enumerate(variation_styles[:count]):
            # Simple rule-based variations (could enhance with Claude)
            var_headline = base_headline
            var_body = base_body

            if style["focus"] == "urgency":
                if not any(w in base_headline.lower() for w in ["now", "today"]):
                    var_headline = base_headline.rstrip("!.") + " - Call Today"
            elif style["focus"] == "question":
                if not base_headline.endswith("?"):
                    var_headline = f"Ready for {base_headline.lower().replace('your ', '').replace('the ', '')}?"
            elif style["focus"] == "action":
                action_words = ["Get", "Start", "Find", "Call", "Take"]
                if not any(base_headline.startswith(w) for w in action_words):
                    var_headline = f"Get {base_headline}"
            elif style["focus"] == "short":
                words = base_headline.split()
                if len(words) > 5:
                    var_headline = " ".join(words[:5])

            variations.append({
                "variation_id": i + 1,
                "headline": var_headline,
                "body": var_body,
                "modification": style["modifier"],
                "pattern_focus": style["focus"]
            })

        return variations


    def grade_ad_copy(
        self,
        headline: str,
        body: str,
        cta_type: Optional[str] = None,
        account_id: Optional[str] = None
    ) -> Dict:
        """
        Grade the headline and body text of an ad based on learned patterns.
        Returns scores (0-100) and detailed analysis.
        """
        # Get learned patterns for comparison
        patterns = self.analyze_copy_performance(account_id, days=30)

        headline_grade = self._grade_headline(headline, patterns)
        body_grade = self._grade_body(body, patterns)

        # Calculate overall copy score (headline 40%, body 60%)
        overall_score = (headline_grade["score"] * 0.4) + (body_grade["score"] * 0.6)

        return {
            "overall_copy_score": round(overall_score, 1),
            "headline": headline_grade,
            "body": body_grade,
            "cta_type": cta_type,
            "recommendations": self._generate_improvement_suggestions(
                headline_grade, body_grade, patterns
            )
        }

    def _grade_headline(self, headline: str, patterns: Dict) -> Dict:
        """Grade a headline based on learned patterns."""
        if not headline:
            return {"score": 0, "issues": ["No headline provided"]}

        score = 50  # Base score
        issues = []
        strengths = []

        headline_lower = headline.lower()
        headline_patterns = patterns.get("headline_patterns", {})
        optimal = patterns.get("optimal_characteristics", {}).get("headline", {})

        # Length analysis
        optimal_chars = optimal.get("recommended_length", {}).get("chars", 50)
        length = len(headline)
        length_diff = abs(length - optimal_chars)

        if length_diff <= 10:
            score += 15
            strengths.append("Optimal length")
        elif length_diff <= 20:
            score += 8
        elif length > optimal_chars + 30:
            score -= 10
            issues.append(f"Too long ({length} chars vs {optimal_chars} optimal)")
        elif length < optimal_chars - 20:
            score -= 5
            issues.append(f"Too short ({length} chars vs {optimal_chars} optimal)")

        # Calculate deviation percentage
        vs_optimal = ((length - optimal_chars) / optimal_chars) * 100 if optimal_chars > 0 else 0

        # Pattern matching
        top_keywords = optimal.get("top_keywords", [])
        matched_keywords = [kw for kw in top_keywords if kw in headline_lower]
        if matched_keywords:
            score += min(15, len(matched_keywords) * 5)
            strengths.append(f"Uses winning keywords: {', '.join(matched_keywords[:3])}")

        # Structure analysis
        structure = None
        if headline.endswith("?"):
            structure = "question"
            if "question" in headline_patterns.get("structures", []):
                score += 10
                strengths.append("Question format works well for your audience")
        elif headline.startswith(("Get", "Call", "Start", "Find", "Take")):
            structure = "action_start"
            score += 10
            strengths.append("Strong action-oriented opening")
        elif "your" in headline_lower or "you" in headline_lower:
            structure = "direct_address"
            score += 5
            strengths.append("Direct address engages reader")
        elif any(num in headline for num in ["24/7", "100%", "#1"]):
            structure = "numbers"
            score += 5

        # Pattern category matching
        categories_matched = []
        for category, keywords in self.pattern_categories.items():
            if any(kw in headline_lower for kw in keywords):
                categories_matched.append(category)

        dominant_patterns = headline_patterns.get("dominant_patterns", [])
        for cat in categories_matched:
            if cat in dominant_patterns:
                score += 5

        if not categories_matched:
            issues.append("Missing emotional/action triggers")

        # Cap score
        score = max(0, min(100, score))

        return {
            "score": round(score, 1),
            "length": length,
            "structure": structure,
            "patterns_matched": categories_matched,
            "vs_optimal": round(vs_optimal, 1),
            "keyword_matches": matched_keywords,
            "strengths": strengths,
            "issues": issues
        }

    def _grade_body(self, body: str, patterns: Dict) -> Dict:
        """Grade body text based on learned patterns."""
        if not body:
            return {"score": 0, "issues": ["No body text provided"]}

        score = 50  # Base score
        issues = []
        strengths = []

        body_lower = body.lower()
        body_patterns = patterns.get("body_patterns", {})
        body_analysis = body_patterns.get("body_analysis", {})
        optimal = patterns.get("optimal_characteristics", {}).get("body", {})

        # Length analysis
        optimal_chars = optimal.get("recommended_length", {}).get("chars", 100)
        length = len(body)
        length_diff = abs(length - optimal_chars)

        if length_diff <= 20:
            score += 10
            strengths.append("Optimal length")
        elif length_diff <= 40:
            score += 5
        elif length > optimal_chars + 50:
            score -= 10
            issues.append(f"Too long ({length} chars vs {optimal_chars} optimal)")

        vs_optimal = ((length - optimal_chars) / optimal_chars) * 100 if optimal_chars > 0 else 0

        # Sentence analysis
        sentences = [s.strip() for s in re.split(r'[.!?]+', body) if s.strip()]
        sentence_count = len(sentences)
        optimal_sentences = body_analysis.get("avg_sentences", 2)

        if abs(sentence_count - optimal_sentences) <= 1:
            score += 8
            strengths.append(f"Good sentence count ({sentence_count})")
        elif sentence_count > optimal_sentences + 2:
            issues.append("Consider shortening - too many sentences")

        # Opening pattern analysis
        opening_pattern = None
        if sentences:
            first_sentence = sentences[0]
            first_lower = first_sentence.lower()

            if first_sentence.endswith("?"):
                opening_pattern = "question_hook"
            elif any(w in first_lower for w in ["struggling", "tired", "ready", "looking for"]):
                opening_pattern = "empathy_hook"
            elif any(w in first_lower for w in ["get", "take", "start", "discover"]):
                opening_pattern = "action_hook"
            elif any(w in first_lower for w in ["we", "our team", "our experts"]):
                opening_pattern = "credibility_hook"
            elif any(w in first_lower for w in ["you deserve", "you can", "your life"]):
                opening_pattern = "benefit_hook"

        top_opening = body_analysis.get("top_opening", "")
        if opening_pattern:
            if opening_pattern == top_opening:
                score += 15
                strengths.append(f"Using your best-performing opening pattern: {opening_pattern}")
            else:
                score += 8
                strengths.append(f"Has opening hook: {opening_pattern}")
        else:
            issues.append("Consider adding an opening hook (empathy, question, or benefit)")

        # CTA ending check
        has_cta = False
        if sentences:
            last_sentence = sentences[-1].lower()
            if any(w in last_sentence for w in ["call", "contact", "reach out", "get started", "learn more", "click", "schedule"]):
                has_cta = True
                if body_analysis.get("pct_with_cta_ending", 0) > 50:
                    score += 12
                    strengths.append("Strong CTA ending (matches your top performers)")
                else:
                    score += 8
                    strengths.append("Has CTA ending")

        if not has_cta:
            if body_analysis.get("pct_with_cta_ending", 0) > 50:
                issues.append("Your top performers end with CTAs - consider adding one")

        # Social proof check
        has_social_proof = any(w in body_lower for w in ["thousands", "clients", "families", "success", "trusted", "proven", "years of"])
        if has_social_proof:
            if body_analysis.get("pct_with_social_proof", 0) > 40:
                score += 10
                strengths.append("Includes social proof (effective for your audience)")
            else:
                score += 5

        # Keyword matching
        top_keywords = optimal.get("top_keywords", [])
        matched_keywords = [kw for kw in top_keywords if kw in body_lower]
        if matched_keywords:
            score += min(10, len(matched_keywords) * 3)
            if len(matched_keywords) >= 2:
                strengths.append(f"Uses winning keywords: {', '.join(matched_keywords[:3])}")

        # Pattern category matching
        categories_matched = []
        for category, keywords in self.pattern_categories.items():
            if any(kw in body_lower for kw in keywords):
                categories_matched.append(category)

        # Determine formula match
        formula_match = None
        winning_formula = body_analysis.get("winning_formula", "")
        if opening_pattern == "empathy_hook" and has_cta:
            formula_match = "Empathy Hook → Support → CTA"
        elif opening_pattern == "benefit_hook" and has_cta:
            formula_match = "Benefit Lead → Details → CTA"
        elif opening_pattern == "action_hook" and has_cta:
            formula_match = "Direct → Value Prop → Strong CTA"

        if formula_match and formula_match == winning_formula:
            score += 10
            strengths.append(f"Matches your winning formula: {formula_match}")

        # Cap score
        score = max(0, min(100, score))

        return {
            "score": round(score, 1),
            "length": length,
            "sentence_count": sentence_count,
            "opening_pattern": opening_pattern,
            "has_cta": has_cta,
            "has_social_proof": has_social_proof,
            "patterns_matched": categories_matched,
            "vs_optimal": round(vs_optimal, 1),
            "formula_match": formula_match,
            "keyword_matches": matched_keywords,
            "strengths": strengths,
            "issues": issues
        }

    def _generate_improvement_suggestions(
        self,
        headline_grade: Dict,
        body_grade: Dict,
        patterns: Dict
    ) -> List[str]:
        """Generate specific improvement suggestions based on grading."""
        suggestions = []

        # Headline suggestions
        h_issues = headline_grade.get("issues", [])
        for issue in h_issues:
            if "Too long" in issue:
                suggestions.append("Shorten your headline - aim for punchy, memorable phrases")
            elif "Too short" in issue:
                suggestions.append("Expand your headline slightly for more impact")
            elif "Missing" in issue:
                top_patterns = patterns.get("headline_patterns", {}).get("dominant_patterns", [])
                if top_patterns:
                    suggestions.append(f"Add emotional triggers - your best ads use: {', '.join(top_patterns[:2])}")

        if headline_grade.get("score", 0) < 60:
            winning = patterns.get("optimal_characteristics", {}).get("headline", {}).get("winning_structures", [])
            if winning:
                suggestions.append(f"Try these headline structures that work for you: {', '.join(winning)}")

        # Body suggestions
        b_issues = body_grade.get("issues", [])
        for issue in b_issues:
            if "shortening" in issue.lower():
                suggestions.append("Trim your body text - shorter copy often performs better")
            elif "opening hook" in issue.lower():
                body_analysis = patterns.get("body_patterns", {}).get("body_analysis", {})
                top_opening = body_analysis.get("top_opening", "empathy_hook")
                opening_examples = {
                    "empathy_hook": "Start with empathy: 'Struggling with...' or 'Ready for a change?'",
                    "question_hook": "Start with a question to engage readers immediately",
                    "action_hook": "Start with action: 'Get the help you need today'",
                    "benefit_hook": "Start with benefits: 'You deserve a better life'"
                }
                suggestions.append(opening_examples.get(top_opening, "Add a strong opening hook"))
            elif "CTA" in issue:
                suggestions.append("End with a clear call-to-action: 'Call now', 'Get started today'")

        # Keyword suggestions
        if not headline_grade.get("keyword_matches") and not body_grade.get("keyword_matches"):
            top_kw = patterns.get("headline_patterns", {}).get("top_keywords", [])[:5]
            if top_kw:
                suggestions.append(f"Consider using these proven keywords: {', '.join(top_kw)}")

        return suggestions


# Singleton instance
copy_learning_service = CopyLearningService()
