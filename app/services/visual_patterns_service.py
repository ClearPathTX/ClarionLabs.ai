"""
Visual Patterns Service

Analyzes ad grades and visual features to extract winning patterns
and provide recommendations for the Media Generator.
"""

from typing import Dict, List, Optional, Tuple
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
import json


class VisualPatternsService:
    """
    Service for analyzing visual patterns from ad performance data
    and providing recommendations for new creative generation.
    """

    # Pattern impact weights based on our scoring model
    PATTERN_WEIGHTS = {
        "has_faces": 15,
        "single_face": 5,
        "has_people": 8,
        "mood_hopeful": 12,
        "mood_warm": 12,
        "mood_inspiring": 12,
        "mood_professional": 6,
        "quality_professional": 10,
        "quality_high": 7,
        "text_minimal": 5,
        "text_moderate": 3,
        "text_heavy": -8,
        "layout_rule_of_thirds": 5,
        "layout_centered": 3,
        "whitespace_moderate": 3,
        "has_logo": 3,
        "color_warm": 3,
        "brightness_bright": 2,
    }

    def get_winning_patterns(self, account_id: Optional[str] = None, min_grade: str = "B") -> Dict:
        """
        Get winning visual patterns from top-performing ads.

        Args:
            account_id: Optional account to filter by. If None, analyzes all accounts.
            min_grade: Minimum grade to consider as "winning" (A, B, C, D, F)

        Returns:
            Dictionary with pattern recommendations and statistics
        """
        db = get_unscoped_session()
        try:
            # Build query based on filters
            where_clause = "WHERE g.overall_grade <= :min_grade"
            params = {"min_grade": min_grade}

            if account_id:
                where_clause += " AND g.account_id = :account_id"
                params["account_id"] = account_id

            # Get visual features from top performers
            query = f"""
                SELECT
                    g.account_id,
                    g.overall_grade,
                    g.overall_score,
                    g.visual_score,
                    g.performance_score,
                    g.current_cpl,
                    g.current_ctr,
                    g.positive_patterns,
                    g.negative_patterns,
                    f.has_faces,
                    f.face_count,
                    f.has_people,
                    f.mood,
                    f.image_quality,
                    f.text_amount,
                    f.text_readability,
                    f.layout_type,
                    f.whitespace_amount,
                    f.has_logo,
                    f.color_temperature,
                    f.brightness
                FROM ad_grades g
                LEFT JOIN ml_image_features f ON g.image_hash = f.image_hash
                {where_clause}
                AND g.grade_date = (SELECT MAX(grade_date) FROM ad_grades g2 WHERE g2.account_id = g.account_id)
                ORDER BY g.overall_score DESC
            """

            results = db.execute(text(query), params).fetchall()

            if not results:
                return {
                    "status": "no_data",
                    "message": "No winning ads found with the specified criteria",
                    "recommendations": self._get_default_recommendations()
                }

            # Analyze patterns across top performers
            pattern_counts = {}
            feature_stats = {
                "has_faces": 0,
                "single_face": 0,
                "has_people": 0,
                "moods": {},
                "qualities": {},
                "text_amounts": {},
                "layouts": {},
                "has_logo": 0,
                "total": len(results)
            }

            avg_cpl = 0
            avg_ctr = 0
            cpl_count = 0
            ctr_count = 0

            for row in results:
                # Count visual features
                if row[9]:  # has_faces
                    feature_stats["has_faces"] += 1
                    if row[10] == 1:  # face_count
                        feature_stats["single_face"] += 1
                if row[11]:  # has_people
                    feature_stats["has_people"] += 1
                if row[18]:  # has_logo
                    feature_stats["has_logo"] += 1

                # Count mood distribution
                mood = row[12] or "unknown"
                feature_stats["moods"][mood] = feature_stats["moods"].get(mood, 0) + 1

                # Count quality distribution
                quality = row[13] or "unknown"
                feature_stats["qualities"][quality] = feature_stats["qualities"].get(quality, 0) + 1

                # Count text amount distribution
                text_amt = row[14] or "unknown"
                feature_stats["text_amounts"][text_amt] = feature_stats["text_amounts"].get(text_amt, 0) + 1

                # Count layout distribution
                layout = row[16] or "unknown"
                feature_stats["layouts"][layout] = feature_stats["layouts"].get(layout, 0) + 1

                # Aggregate positive patterns
                if row[7]:  # positive_patterns JSON
                    patterns = json.loads(row[7]) if isinstance(row[7], str) else row[7]
                    for pattern in patterns:
                        pattern_counts[pattern] = pattern_counts.get(pattern, 0) + 1

                # Track performance metrics
                if row[5]:  # current_cpl
                    avg_cpl += float(row[5])
                    cpl_count += 1
                if row[6]:  # current_ctr
                    avg_ctr += float(row[6])
                    ctr_count += 1

            # Calculate percentages
            total = feature_stats["total"]
            face_pct = (feature_stats["has_faces"] / total * 100) if total > 0 else 0
            people_pct = (feature_stats["has_people"] / total * 100) if total > 0 else 0
            logo_pct = (feature_stats["has_logo"] / total * 100) if total > 0 else 0

            # Get top mood
            top_mood = max(feature_stats["moods"].items(), key=lambda x: x[1])[0] if feature_stats["moods"] else "hopeful"

            # Get top quality
            top_quality = max(feature_stats["qualities"].items(), key=lambda x: x[1])[0] if feature_stats["qualities"] else "professional"

            # Get text recommendation
            text_rec = "minimal"
            if feature_stats["text_amounts"]:
                top_text = max(feature_stats["text_amounts"].items(), key=lambda x: x[1])[0]
                if top_text != "unknown":
                    text_rec = top_text

            # Build recommendations
            recommendations = self._build_recommendations(
                face_pct, people_pct, logo_pct, top_mood, top_quality, text_rec, pattern_counts
            )

            # Fetch learned weights from ml_visual_patterns if available
            learned_weights = []
            if account_id:
                try:
                    lw_rows = db.execute(text("""
                        SELECT pattern_type, pattern_name, lift_percentage,
                               confidence_score, insight_text, recommendation,
                               sample_size, avg_cpl_with_pattern, avg_cpl_without_pattern
                        FROM ml_visual_patterns
                        WHERE account_id = :aid AND confidence_score >= 0.5 AND sample_size >= 10
                        ORDER BY ABS(lift_percentage) DESC
                    """), {"aid": account_id}).fetchall()
                    for lw in lw_rows:
                        learned_weights.append({
                            "type": lw[0], "name": lw[1],
                            "lift": round(lw[2], 1) if lw[2] else 0,
                            "confidence": round(lw[3], 2) if lw[3] else 0,
                            "insight": lw[4], "recommendation": lw[5],
                            "sample_size": lw[6],
                            "cpl_with": round(lw[7], 2) if lw[7] else None,
                            "cpl_without": round(lw[8], 2) if lw[8] else None,
                        })
                except Exception as lw_err:
                    logger.warning(f"Failed to fetch learned weights: {lw_err}")

            return {
                "status": "success",
                "account_id": account_id,
                "sample_size": total,
                "min_grade": min_grade,
                "performance": {
                    "avg_cpl": round(avg_cpl / cpl_count, 2) if cpl_count > 0 else None,
                    "avg_ctr": round(avg_ctr / ctr_count * 100, 2) if ctr_count > 0 else None,
                },
                "pattern_distribution": {
                    "faces_present": round(face_pct, 1),
                    "people_present": round(people_pct, 1),
                    "logo_present": round(logo_pct, 1),
                    "top_mood": top_mood,
                    "top_quality": top_quality,
                    "top_text_amount": text_rec,
                    "moods": feature_stats["moods"],
                    "qualities": feature_stats["qualities"],
                },
                "top_patterns": sorted(
                    pattern_counts.items(),
                    key=lambda x: x[1],
                    reverse=True
                )[:10],
                "recommendations": recommendations,
                "learned_weights": learned_weights,
            }

        except Exception as e:
            logger.error(f"Error getting winning patterns: {e}")
            return {
                "status": "error",
                "error": str(e),
                "recommendations": self._get_default_recommendations()
            }
        finally:
            db.close()

    def _build_recommendations(
        self,
        face_pct: float,
        people_pct: float,
        logo_pct: float,
        top_mood: str,
        top_quality: str,
        text_rec: str,
        pattern_counts: Dict
    ) -> Dict:
        """Build actionable recommendations based on pattern analysis."""

        recs = {
            "style_preset": "cinematic",  # Default
            "mood_tone": "hopeful",  # Default
            "visual_guidelines": [],
            "text_overlay": {
                "recommended_amount": text_rec,
                "position": "bottom",
                "alignment": "center"
            },
            "prompt_enhancements": []
        }

        # Map mood to Media Generator mood_tone
        mood_mapping = {
            "hopeful": "hopeful",
            "warm": "warm",
            "inspiring": "inspiring",
            "professional": "professional",
            "calm": "calm",
            "friendly": "warm",
            "uplifting": "inspiring",
        }
        recs["mood_tone"] = mood_mapping.get(top_mood.lower(), "hopeful")

        # Set style based on quality
        if top_quality.lower() == "professional":
            recs["style_preset"] = "corporate"
        elif top_quality.lower() in ["high", "artistic"]:
            recs["style_preset"] = "cinematic"

        # Build visual guidelines
        if face_pct > 60:
            recs["visual_guidelines"].append({
                "type": "include_faces",
                "importance": "high",
                "description": f"{round(face_pct)}% of top ads include human faces",
                "prompt_addition": "featuring a friendly, relatable person"
            })
        elif face_pct > 30:
            recs["visual_guidelines"].append({
                "type": "consider_faces",
                "importance": "medium",
                "description": f"{round(face_pct)}% of top ads include human faces",
                "prompt_addition": "optionally featuring a person"
            })

        if people_pct > 50:
            recs["visual_guidelines"].append({
                "type": "include_people",
                "importance": "medium",
                "description": f"{round(people_pct)}% of top ads show people",
                "prompt_addition": "showing people in the scene"
            })

        if logo_pct > 70:
            recs["visual_guidelines"].append({
                "type": "include_logo",
                "importance": "high",
                "description": f"{round(logo_pct)}% of top ads have logos",
                "prompt_addition": None  # Logo added separately
            })

        # Text recommendations
        if text_rec == "minimal":
            recs["visual_guidelines"].append({
                "type": "minimal_text",
                "importance": "medium",
                "description": "Top ads use minimal text overlay",
                "prompt_addition": "with clean, uncluttered composition leaving space for text"
            })
        elif text_rec == "heavy":
            recs["text_overlay"]["warning"] = "Heavy text overlay correlates with lower performance"

        # Build prompt enhancements from top patterns
        enhancement_phrases = []
        for pattern, count in sorted(pattern_counts.items(), key=lambda x: x[1], reverse=True)[:5]:
            if "face" in pattern.lower():
                enhancement_phrases.append("with expressive human faces")
            elif "warm" in pattern.lower() or "hopeful" in pattern.lower():
                enhancement_phrases.append("warm, inviting atmosphere")
            elif "professional" in pattern.lower():
                enhancement_phrases.append("polished, professional aesthetic")
            elif "bright" in pattern.lower():
                enhancement_phrases.append("bright, well-lit scene")

        recs["prompt_enhancements"] = list(set(enhancement_phrases))[:3]

        return recs

    def _get_default_recommendations(self) -> Dict:
        """Get default recommendations when no data is available."""
        return {
            "style_preset": "cinematic",
            "mood_tone": "hopeful",
            "visual_guidelines": [
                {
                    "type": "include_faces",
                    "importance": "high",
                    "description": "Ads with human faces typically perform better",
                    "prompt_addition": "featuring a friendly, relatable person"
                },
                {
                    "type": "warm_mood",
                    "importance": "medium",
                    "description": "Warm, hopeful moods correlate with better CPL",
                    "prompt_addition": "with warm, inviting atmosphere"
                }
            ],
            "text_overlay": {
                "recommended_amount": "minimal",
                "position": "bottom",
                "alignment": "center"
            },
            "prompt_enhancements": [
                "warm, inviting atmosphere",
                "professional quality lighting",
                "clean composition with space for text"
            ]
        }

    def enhance_prompt_with_patterns(
        self,
        base_prompt: str,
        account_id: Optional[str] = None
    ) -> Tuple[str, Dict]:
        """
        Enhance a generation prompt with winning visual patterns.

        Args:
            base_prompt: The original user prompt
            account_id: Optional account to get patterns from

        Returns:
            Tuple of (enhanced_prompt, recommendations_used)
        """
        patterns = self.get_winning_patterns(account_id, min_grade="B")

        if patterns.get("status") != "success":
            # Use defaults
            recs = self._get_default_recommendations()
        else:
            recs = patterns.get("recommendations", {})

        # Build enhancement string
        enhancements = []

        # Add visual guideline prompts
        for guideline in recs.get("visual_guidelines", []):
            if guideline.get("prompt_addition"):
                enhancements.append(guideline["prompt_addition"])

        # Add prompt enhancements
        enhancements.extend(recs.get("prompt_enhancements", []))

        # Combine into enhanced prompt
        if enhancements:
            enhancement_str = ", ".join(enhancements)
            enhanced_prompt = f"{base_prompt}. Visual style: {enhancement_str}."
        else:
            enhanced_prompt = base_prompt

        return enhanced_prompt, recs

    def validate_creative(self, visual_features: Dict) -> Dict:
        """
        Validate a creative's visual features against winning patterns.

        Args:
            visual_features: Dictionary of visual features from Claude Vision analysis

        Returns:
            Validation result with score and recommendations
        """
        score = 50.0  # Base score
        positives = []
        negatives = []
        suggestions = []

        # Check faces
        if visual_features.get("has_faces"):
            score += self.PATTERN_WEIGHTS["has_faces"]
            positives.append("Has human faces - builds trust and connection")
            if visual_features.get("face_count") == 1:
                score += self.PATTERN_WEIGHTS["single_face"]
                positives.append("Single face focus - clear visual hierarchy")
        else:
            suggestions.append("Consider adding a human face to build connection")

        # Check people
        if visual_features.get("has_people"):
            score += self.PATTERN_WEIGHTS["has_people"]
            positives.append("Shows people - relatable imagery")

        # Check mood
        mood = visual_features.get("mood", "").lower()
        if mood in ["hopeful", "warm", "inspiring"]:
            score += self.PATTERN_WEIGHTS.get(f"mood_{mood}", 10)
            positives.append(f"'{mood}' mood - high emotional appeal")
        elif mood in ["urgent", "clinical", "cold"]:
            score -= 5
            negatives.append(f"'{mood}' mood may feel impersonal")
            suggestions.append("Consider a warmer, more inviting mood")

        # Check quality
        quality = visual_features.get("image_quality", "").lower()
        if quality == "professional":
            score += self.PATTERN_WEIGHTS["quality_professional"]
            positives.append("Professional quality - builds credibility")
        elif quality == "low":
            score -= 10
            negatives.append("Low quality image hurts credibility")
            suggestions.append("Use higher resolution, professional imagery")

        # Check text amount
        text_amount = visual_features.get("text_amount", "").lower()
        if text_amount == "minimal":
            score += self.PATTERN_WEIGHTS["text_minimal"]
            positives.append("Minimal text - clean and focused")
        elif text_amount == "heavy":
            score += self.PATTERN_WEIGHTS["text_heavy"]  # Negative
            negatives.append("Heavy text overlay - cluttered, hard to read")
            suggestions.append("Reduce text overlay for cleaner design")

        # Check logo
        if visual_features.get("has_logo"):
            score += self.PATTERN_WEIGHTS["has_logo"]
            positives.append("Logo present - brand reinforcement")

        # Clamp score
        score = max(0, min(100, score))

        # Determine grade
        if score >= 90:
            grade = "A"
        elif score >= 80:
            grade = "B"
        elif score >= 70:
            grade = "C"
        elif score >= 60:
            grade = "D"
        else:
            grade = "F"

        return {
            "predicted_score": round(score, 1),
            "predicted_grade": grade,
            "positives": positives,
            "negatives": negatives,
            "suggestions": suggestions,
            "ready_for_production": grade in ["A", "B"],
            "confidence": "high" if visual_features else "low"
        }


# Singleton instance
visual_patterns_service = VisualPatternsService()
