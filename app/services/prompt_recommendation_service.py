"""
Prompt Recommendation Service

Generates AI-powered creative prompts based on:
1. Meta Ads performance analytics (top performing ads, CTAs, demographics)
2. Visual pattern learning (from Claude Vision analysis)
3. Ad grading insights (what visual elements drive performance)
4. Historical campaign performance

This service bridges analytics data with the Media Generator to create
data-driven creative prompts that are optimized for conversions.
"""

from typing import Dict, List, Optional, Tuple
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.services.visual_patterns_service import visual_patterns_service
import json
from datetime import datetime, timedelta


class PromptRecommendationService:
    """
    Service for generating recommended prompts based on Meta ads analytics
    and learned visual patterns.
    """

    def __init__(self):
        # Industry-specific prompt templates for rehab/treatment centers
        self.industry_templates = {
            "addiction_treatment": {
                "themes": [
                    "recovery journey", "new beginnings", "hope and healing",
                    "family reunification", "second chances", "breaking free"
                ],
                "subjects": [
                    "person looking hopeful at sunrise",
                    "supportive counselor with patient",
                    "family embracing after recovery",
                    "person walking toward light",
                    "serene nature scene with person meditating"
                ],
                "mood_words": ["hopeful", "warm", "caring", "supportive", "peaceful"]
            },
            "mental_health": {
                "themes": [
                    "mental wellness", "finding peace", "self-discovery",
                    "breaking stigma", "healing journey", "inner strength"
                ],
                "subjects": [
                    "calm person in peaceful setting",
                    "therapy session with supportive therapist",
                    "person practicing mindfulness",
                    "sunrise representing new day"
                ],
                "mood_words": ["calming", "reassuring", "gentle", "empowering"]
            }
        }

    def get_recommended_prompts(
        self,
        account_id: Optional[str] = None,
        days: int = 30,
        count: int = 5
    ) -> Dict:
        """
        Generate recommended prompts based on account performance data.

        Args:
            account_id: Meta account ID to analyze
            days: Number of days of performance data to consider
            count: Number of prompts to generate

        Returns:
            Dictionary with recommended prompts and analytics insights
        """
        db = get_unscoped_session()
        try:
            # 1. Get visual patterns from ad grading
            patterns = visual_patterns_service.get_winning_patterns(account_id, min_grade="B")

            # 2. Get top performing creatives data
            creative_insights = self._get_creative_insights(db, account_id, days)

            # 3. Get demographic insights
            demographic_insights = self._get_demographic_insights(db, account_id, days)

            # 4. Get CTA performance
            cta_insights = self._get_cta_insights(db, account_id, days)

            # 5. Generate prompts based on all insights
            prompts = self._generate_prompts(
                patterns,
                creative_insights,
                demographic_insights,
                cta_insights,
                count
            )

            return {
                "status": "success",
                "account_id": account_id,
                "analysis_period_days": days,
                "generated_at": datetime.utcnow().isoformat(),
                "recommended_prompts": prompts,
                "insights_used": {
                    "visual_patterns": patterns.get("status") == "success",
                    "creative_insights": len(creative_insights.get("top_creatives", [])) > 0,
                    "demographic_insights": len(demographic_insights) > 0,
                    "cta_insights": len(cta_insights) > 0
                },
                "analytics_summary": {
                    "top_performing_themes": creative_insights.get("top_themes", []),
                    "best_demographics": demographic_insights[:3] if demographic_insights else [],
                    "best_ctas": cta_insights[:3] if cta_insights else [],
                    "visual_recommendations": patterns.get("recommendations", {})
                }
            }

        except Exception as e:
            logger.error(f"Error generating recommended prompts: {e}")
            return {
                "status": "error",
                "error": str(e),
                "recommended_prompts": self._get_default_prompts()
            }
        finally:
            db.close()

    def _get_creative_insights(self, db: Session, account_id: Optional[str], days: int) -> Dict:
        """Get insights from top performing creatives."""
        try:
            where_clause = "WHERE date >= CURRENT_DATE - :days"
            params = {"days": days}

            if account_id:
                where_clause += " AND account_id = :account_id"
                params["account_id"] = account_id

            # Get top creatives by CPL (lower is better)
            query = f"""
                SELECT
                    c.headline,
                    c.body,
                    c.cta_type,
                    c.image_hash,
                    SUM(i.spend) as total_spend,
                    SUM(
                        COALESCE(
                            (SELECT SUM((elem->>'value')::int)
                             FROM jsonb_array_elements(i.actions) elem
                             WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                            ), 0
                        )
                    ) as total_leads,
                    CASE
                        WHEN SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(i.actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        ) > 0
                        THEN SUM(i.spend) / SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(i.actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        )
                        ELSE NULL
                    END as cpl
                FROM meta_ads_insights_daily i
                JOIN meta_ads_ads a ON i.ad_id = a.ad_id
                JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                {where_clause}
                AND (i.actions IS NULL OR jsonb_typeof(i.actions) = 'array')
                GROUP BY c.headline, c.body, c.cta_type, c.image_hash
                HAVING SUM(
                    COALESCE(
                        (SELECT SUM((elem->>'value')::int)
                         FROM jsonb_array_elements(i.actions) elem
                         WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                        ), 0
                    )
                ) >= 1
                ORDER BY cpl ASC NULLS LAST
                LIMIT 10
            """

            results = db.execute(text(query), params).fetchall()

            top_creatives = []
            themes = []
            headlines = []

            for row in results:
                headline = row[0] or ""
                body = row[1] or ""
                cta = row[2]
                leads = int(row[5]) if row[5] else 0
                cpl = float(row[6]) if row[6] else None

                top_creatives.append({
                    "headline": headline,
                    "body_snippet": body[:100] if body else "",
                    "cta_type": cta,
                    "leads": leads,
                    "cpl": round(cpl, 2) if cpl else None
                })

                # Extract themes from headlines
                if headline:
                    headlines.append(headline.lower())

            # Analyze common themes
            theme_keywords = {
                "recovery": ["recovery", "recover", "healing", "heal"],
                "hope": ["hope", "hopeful", "new beginning", "fresh start"],
                "help": ["help", "support", "care", "assistance"],
                "family": ["family", "loved ones", "together"],
                "freedom": ["free", "freedom", "break free", "liberate"],
                "treatment": ["treatment", "program", "center", "facility"],
                "call": ["call", "contact", "reach out", "speak"]
            }

            for theme, keywords in theme_keywords.items():
                for headline in headlines:
                    if any(kw in headline for kw in keywords):
                        if theme not in themes:
                            themes.append(theme)
                        break

            return {
                "top_creatives": top_creatives,
                "top_themes": themes[:5],
                "sample_headlines": headlines[:5]
            }

        except Exception as e:
            logger.warning(f"Error getting creative insights: {e}")
            return {"top_creatives": [], "top_themes": [], "sample_headlines": []}

    def _get_demographic_insights(self, db: Session, account_id: Optional[str], days: int) -> List[Dict]:
        """Get insights on best performing demographics."""
        try:
            where_clause = "WHERE date >= CURRENT_DATE - :days"
            params = {"days": days}

            if account_id:
                where_clause += " AND account_id = :account_id"
                params["account_id"] = account_id

            query = f"""
                SELECT
                    age,
                    gender,
                    SUM(spend) as total_spend,
                    SUM(
                        COALESCE(
                            (SELECT SUM((elem->>'value')::int)
                             FROM jsonb_array_elements(actions) elem
                             WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                            ), 0
                        )
                    ) as total_leads,
                    CASE
                        WHEN SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        ) > 0
                        THEN SUM(spend) / SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        )
                        ELSE NULL
                    END as cpl
                FROM meta_ads_insights_daily
                {where_clause}
                AND age IS NOT NULL
                AND (actions IS NULL OR jsonb_typeof(actions) = 'array')
                GROUP BY age, gender
                HAVING SUM(
                    COALESCE(
                        (SELECT SUM((elem->>'value')::int)
                         FROM jsonb_array_elements(actions) elem
                         WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                        ), 0
                    )
                ) >= 1
                ORDER BY cpl ASC NULLS LAST
                LIMIT 5
            """

            results = db.execute(text(query), params).fetchall()

            demographics = []
            for row in results:
                demographics.append({
                    "age_group": row[0],
                    "gender": row[1],
                    "leads": int(row[3]) if row[3] else 0,
                    "cpl": round(float(row[4]), 2) if row[4] else None
                })

            return demographics

        except Exception as e:
            logger.warning(f"Error getting demographic insights: {e}")
            return []

    def _get_cta_insights(self, db: Session, account_id: Optional[str], days: int) -> List[Dict]:
        """Get insights on best performing CTAs."""
        try:
            where_clause = "WHERE i.date >= CURRENT_DATE - :days"
            params = {"days": days}

            if account_id:
                where_clause += " AND i.account_id = :account_id"
                params["account_id"] = account_id

            query = f"""
                SELECT
                    c.cta_type,
                    COUNT(DISTINCT a.ad_id) as ad_count,
                    SUM(i.spend) as total_spend,
                    SUM(
                        COALESCE(
                            (SELECT SUM((elem->>'value')::int)
                             FROM jsonb_array_elements(i.actions) elem
                             WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                            ), 0
                        )
                    ) as total_leads,
                    CASE
                        WHEN SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(i.actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        ) > 0
                        THEN SUM(i.spend) / SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(i.actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                                ), 0
                            )
                        )
                        ELSE NULL
                    END as cpl
                FROM meta_ads_insights_daily i
                JOIN meta_ads_ads a ON i.ad_id = a.ad_id
                JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                {where_clause}
                AND c.cta_type IS NOT NULL
                AND (i.actions IS NULL OR jsonb_typeof(i.actions) = 'array')
                GROUP BY c.cta_type
                HAVING SUM(
                    COALESCE(
                        (SELECT SUM((elem->>'value')::int)
                         FROM jsonb_array_elements(i.actions) elem
                         WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead')
                        ), 0
                    )
                ) >= 1
                ORDER BY cpl ASC NULLS LAST
            """

            results = db.execute(text(query), params).fetchall()

            ctas = []
            for row in results:
                ctas.append({
                    "cta_type": row[0],
                    "ad_count": int(row[1]) if row[1] else 0,
                    "leads": int(row[3]) if row[3] else 0,
                    "cpl": round(float(row[4]), 2) if row[4] else None
                })

            return ctas

        except Exception as e:
            logger.warning(f"Error getting CTA insights: {e}")
            return []

    def _generate_prompts(
        self,
        patterns: Dict,
        creative_insights: Dict,
        demographic_insights: List[Dict],
        cta_insights: List[Dict],
        count: int
    ) -> List[Dict]:
        """Generate recommended prompts based on all insights."""
        prompts = []

        # Get visual recommendations
        visual_recs = patterns.get("recommendations", {})
        pattern_dist = patterns.get("pattern_distribution", {})

        # Base visual elements to include
        visual_elements = []
        if pattern_dist.get("faces_present", 0) > 50:
            visual_elements.append("featuring a friendly, relatable person")
        if pattern_dist.get("top_mood"):
            visual_elements.append(f"with a {pattern_dist['top_mood']} mood")
        if pattern_dist.get("top_quality"):
            visual_elements.append(f"{pattern_dist['top_quality']} quality lighting")

        # Get best CTA
        best_cta = cta_insights[0]["cta_type"] if cta_insights else "Call Now"
        cta_mapping = {
            "CALL_NOW": "Call Now",
            "LEARN_MORE": "Learn More",
            "GET_QUOTE": "Get Help Today",
            "CONTACT_US": "Contact Us",
            "SIGN_UP": "Start Your Journey",
            "BOOK_NOW": "Book Now"
        }
        suggested_cta = cta_mapping.get(best_cta, "Call Now")

        # Get target demographic description
        demo_description = ""
        if demographic_insights:
            top_demo = demographic_insights[0]
            age = top_demo.get("age_group", "")
            gender = top_demo.get("gender", "")
            if age and gender:
                demo_description = f"targeting {gender.lower()} {age}"

        # Get themes from creative insights
        themes = creative_insights.get("top_themes", [])

        # Generate prompts for different scenarios
        prompt_templates = [
            {
                "type": "recovery_journey",
                "base": "A person taking their first steps on a recovery journey, walking toward a bright sunrise over serene mountains",
                "headline_suggestion": "Your Recovery Starts Today",
                "target_emotion": "hope"
            },
            {
                "type": "family_support",
                "base": "A loving family embracing, reunited after treatment, in a warm sunlit room",
                "headline_suggestion": "Get Your Family Back",
                "target_emotion": "love"
            },
            {
                "type": "professional_help",
                "base": "A caring counselor speaking with a patient in a comfortable, modern treatment center",
                "headline_suggestion": "Expert Care When You Need It",
                "target_emotion": "trust"
            },
            {
                "type": "new_beginning",
                "base": "A person standing at the edge of a cliff overlooking a beautiful valley at dawn, symbolizing new beginnings",
                "headline_suggestion": "A Fresh Start Awaits",
                "target_emotion": "inspiration"
            },
            {
                "type": "peaceful_healing",
                "base": "A serene outdoor therapy session in a beautiful garden setting with natural sunlight",
                "headline_suggestion": "Find Peace in Recovery",
                "target_emotion": "calm"
            },
            {
                "type": "strength_courage",
                "base": "A confident person looking forward with determination, backlit by warm golden light",
                "headline_suggestion": "Find Your Strength",
                "target_emotion": "empowerment"
            },
            {
                "type": "community_support",
                "base": "A supportive group therapy session with people sharing and connecting in a welcoming space",
                "headline_suggestion": "You're Not Alone",
                "target_emotion": "belonging"
            }
        ]

        # Build prompts with visual enhancements
        for i, template in enumerate(prompt_templates[:count]):
            # Combine base prompt with visual elements
            visual_additions = ", ".join(visual_elements) if visual_elements else ""
            enhanced_prompt = template["base"]
            if visual_additions:
                enhanced_prompt = f"{template['base']}, {visual_additions}"

            # Add professional quality requirements
            enhanced_prompt += ". Professional photography quality, clean composition with space for text overlay at bottom."

            prompts.append({
                "id": i + 1,
                "type": template["type"],
                "prompt": enhanced_prompt,
                "suggested_headline": template["headline_suggestion"],
                "suggested_cta": suggested_cta,
                "target_emotion": template["target_emotion"],
                "visual_elements_applied": visual_elements,
                "style_preset": visual_recs.get("style_preset", "corporate"),
                "mood_tone": visual_recs.get("mood_tone", "hopeful"),
                "data_driven_insights": {
                    "based_on_patterns": patterns.get("status") == "success",
                    "demographic_optimized": demo_description if demo_description else None,
                    "cta_optimized": best_cta if cta_insights else None
                }
            })

        return prompts

    def _get_default_prompts(self) -> List[Dict]:
        """Get default prompts when analytics data is unavailable."""
        return [
            {
                "id": 1,
                "type": "recovery_journey",
                "prompt": "A hopeful person taking their first steps on a recovery journey, walking toward a bright sunrise over peaceful mountains, featuring a friendly face with warm expression, professional photography quality, clean composition with space for text overlay at bottom.",
                "suggested_headline": "Your Recovery Starts Today",
                "suggested_cta": "Call Now",
                "target_emotion": "hope",
                "style_preset": "corporate",
                "mood_tone": "hopeful"
            },
            {
                "id": 2,
                "type": "professional_help",
                "prompt": "A caring counselor in a comfortable modern treatment center speaking supportively with a patient, warm professional lighting, inviting atmosphere, clean composition with text space.",
                "suggested_headline": "Expert Care Available 24/7",
                "suggested_cta": "Get Help Now",
                "target_emotion": "trust",
                "style_preset": "corporate",
                "mood_tone": "professional"
            },
            {
                "id": 3,
                "type": "new_beginning",
                "prompt": "A person standing confidently at sunrise overlooking a beautiful landscape, symbolizing a fresh start and new life chapter, warm golden light, hopeful atmosphere.",
                "suggested_headline": "A New Chapter Begins",
                "suggested_cta": "Start Today",
                "target_emotion": "inspiration",
                "style_preset": "cinematic",
                "mood_tone": "inspiring"
            }
        ]

    def get_prompt_for_topic(
        self,
        topic: str,
        account_id: Optional[str] = None
    ) -> Dict:
        """
        Generate a single optimized prompt for a specific topic.

        Args:
            topic: The topic/subject for the ad (e.g., "addiction treatment", "family recovery")
            account_id: Optional account ID for account-specific patterns

        Returns:
            Single optimized prompt with all enhancements
        """
        # Get visual patterns
        patterns = visual_patterns_service.get_winning_patterns(account_id, min_grade="B")
        visual_recs = patterns.get("recommendations", {})
        pattern_dist = patterns.get("pattern_distribution", {})

        # Build visual elements
        visual_elements = []
        if pattern_dist.get("faces_present", 0) > 50:
            visual_elements.append("featuring a friendly, relatable person with a warm expression")
        visual_elements.append(f"{pattern_dist.get('top_mood', 'hopeful')} atmosphere")
        visual_elements.append("professional photography quality")
        visual_elements.append("clean composition with space for text overlay at bottom")

        # Enhance the topic into a full prompt
        enhanced_prompt = f"A compelling visual for {topic}, {', '.join(visual_elements)}."

        return {
            "topic": topic,
            "enhanced_prompt": enhanced_prompt,
            "visual_elements": visual_elements,
            "style_preset": visual_recs.get("style_preset", "corporate"),
            "mood_tone": visual_recs.get("mood_tone", "hopeful"),
            "pattern_data_used": patterns.get("status") == "success"
        }


# Singleton instance
prompt_recommendation_service = PromptRecommendationService()
