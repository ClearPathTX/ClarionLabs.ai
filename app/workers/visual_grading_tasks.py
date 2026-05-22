"""
Visual Analysis and Ad Grading Celery Tasks

Daily tasks that:
1. Analyze any new images added to S3
2. Grade all active ads based on visual features and performance
3. Store grades in ad_grades table for tracking
"""

import json
import math
from datetime import datetime, timedelta
from typing import Optional, Tuple, Dict, Any, List
from loguru import logger
from celery import shared_task

from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.services.vision_analyzer import analyze_image_from_url, flatten_analysis_to_features
from sqlalchemy import text
import boto3
from botocore.config import Config
import os


# ---------------------------------------------------------------------------
# Grading thresholds + minimums (centralized so the logic stays inspectable)
# ---------------------------------------------------------------------------
#
# Visual-vs-performance blend (Fix 3):
#   - At <500 impressions, an ad has barely run and CTR/CPL signal is noise.
#     Weight visuals at ~60% so newcomers aren't punished by tiny denominators.
#   - At >10k impressions, the ad has produced reliable performance signal.
#     Weight performance at ~70% so battle-tested winners/losers reflect reality.
#   - A sigmoid centered at 2k impressions interpolates between the two.
PERF_WEIGHT_FLOOR = 0.40   # min weight on performance (brand-new ads)
PERF_WEIGHT_CEIL = 0.70    # max weight on performance (well-tested ads)
PERF_BLEND_CENTER = 2000   # impressions at which the curve crosses midpoint
PERF_BLEND_SLOPE = 1.0 / 1500  # softens the transition over ~3k impressions

# Learned-weights threshold (Fix 2): a pattern row needs at least this sample
# size before we trust it more than the static rubric. Matches the producer
# sigmoid: confidence >= 0.5 at sample_size = 10.
LEARNED_MIN_SAMPLE = 10
LEARNED_MIN_CONFIDENCE = 0.5

# Zero-impression guard (Fix 1): below this we don't grade the ad at all —
# its row is skipped, dashboard renders it as ungraded.
MIN_IMPRESSIONS_TO_GRADE = 1


# S3 Configuration
S3_BUCKET_NAME = os.getenv("S3_META_ADS_BUCKET")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")


def get_s3_client():
    """Create S3 client."""
    return boto3.client(
        's3',
        region_name=AWS_REGION,
        config=Config(signature_version='s3v4')
    )


def get_presigned_url(s3_client, bucket: str, key: str, expires_in: int = 3600) -> str:
    """Generate a presigned URL for an S3 object."""
    return s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': bucket, 'Key': key},
        ExpiresIn=expires_in
    )


def score_to_grade(score: float) -> str:
    """Convert numeric score (0-100) to letter grade."""
    if score >= 90:
        return 'A'
    elif score >= 80:
        return 'B'
    elif score >= 70:
        return 'C'
    elif score >= 60:
        return 'D'
    else:
        return 'F'


def calculate_visual_score(features: dict) -> tuple[float, list, list]:
    """
    Calculate visual score based on image features.
    Returns (score, positive_patterns, negative_patterns)

    Scoring based on patterns discovered from analysis:
    - Faces/people tend to perform better
    - Warm/hopeful moods correlate with better CTR
    - Professional quality images perform better
    - Moderate text overlay is good, too much is bad
    - Good composition (rule-of-thirds, clear focal point)
    """
    score = 50.0  # Start at baseline
    positive_patterns = []
    negative_patterns = []

    # People/Faces (high impact - up to +20)
    if features.get('has_faces'):
        score += 15
        positive_patterns.append("Has human faces - builds trust and connection")
        if features.get('face_count', 0) == 1:
            score += 5
            positive_patterns.append("Single face focus - clear visual hierarchy")
    elif features.get('has_people'):
        score += 8
        positive_patterns.append("Shows people - relatable imagery")

    # Mood (medium impact - up to +15)
    mood = features.get('mood', '').lower()
    high_performing_moods = ['hopeful', 'warm', 'inspiring', 'calming']
    medium_performing_moods = ['professional', 'friendly']
    low_performing_moods = ['urgent', 'clinical', 'cold']

    if mood in high_performing_moods:
        score += 12
        positive_patterns.append(f"'{mood}' mood - high emotional appeal")
    elif mood in medium_performing_moods:
        score += 6
        positive_patterns.append(f"'{mood}' mood - solid emotional tone")
    elif mood in low_performing_moods:
        score -= 5
        negative_patterns.append(f"'{mood}' mood - may feel impersonal")

    # Image Quality (medium impact - up to +10)
    quality = features.get('image_quality', '').lower()
    if quality == 'professional':
        score += 10
        positive_patterns.append("Professional quality - builds credibility")
    elif quality == 'high':
        score += 7
        positive_patterns.append("High quality image")
    elif quality == 'low':
        score -= 10
        negative_patterns.append("Low quality image - hurts credibility")

    # Text Overlay (medium impact)
    text_amount = features.get('text_amount', '').lower()
    if text_amount == 'minimal':
        score += 5
        positive_patterns.append("Minimal text - clean and focused")
    elif text_amount == 'moderate':
        score += 3
        positive_patterns.append("Moderate text - good balance")
    elif text_amount == 'heavy':
        score -= 8
        negative_patterns.append("Heavy text overlay - cluttered, hard to read")

    text_readability = features.get('text_readability', '').lower()
    if text_readability == 'excellent':
        score += 5
        positive_patterns.append("Excellent text readability")
    elif text_readability == 'poor':
        score -= 5
        negative_patterns.append("Poor text readability")

    # Composition (low-medium impact - up to +8)
    layout = features.get('layout_type', '').lower()
    if layout == 'rule-of-thirds':
        score += 5
        positive_patterns.append("Rule-of-thirds composition - visually pleasing")
    elif layout == 'centered':
        score += 3
        positive_patterns.append("Centered composition - clear focus")

    whitespace = features.get('whitespace_amount', '').lower()
    if whitespace == 'moderate':
        score += 3
        positive_patterns.append("Good whitespace balance")
    elif whitespace == 'minimal':
        score -= 3
        negative_patterns.append("Minimal whitespace - may feel cramped")

    # Branding (low impact)
    if features.get('has_logo'):
        score += 3
        positive_patterns.append("Logo present - brand reinforcement")

    # Color (low impact)
    color_temp = features.get('color_temperature', '').lower()
    if color_temp == 'warm':
        score += 3
        positive_patterns.append("Warm colors - inviting feel")

    brightness = features.get('brightness', '').lower()
    if brightness == 'bright':
        score += 2
        positive_patterns.append("Bright imagery - positive energy")
    elif brightness == 'dark':
        score -= 2
        negative_patterns.append("Dark imagery - may feel heavy")

    # Clamp score to 0-100
    score = max(0, min(100, score))

    return score, positive_patterns, negative_patterns


def calculate_performance_score(ctr: float, cpl: float, avg_ctr: float, avg_cpl: float) -> tuple[float, float, float]:
    """
    Calculate performance score based on CTR and CPL relative to account average.
    Returns (score, ctr_vs_avg, cpl_vs_avg)
    """
    score = 50.0  # Start at baseline

    # CTR comparison (higher is better)
    if avg_ctr and avg_ctr > 0:
        ctr_vs_avg = ((ctr - avg_ctr) / avg_ctr) * 100  # Percentage difference
        if ctr_vs_avg > 50:
            score += 25
        elif ctr_vs_avg > 25:
            score += 15
        elif ctr_vs_avg > 0:
            score += 8
        elif ctr_vs_avg > -25:
            score -= 5
        else:
            score -= 15
    else:
        ctr_vs_avg = 0

    # CPL comparison (lower is better)
    if avg_cpl and avg_cpl > 0 and cpl and cpl > 0:
        cpl_vs_avg = ((avg_cpl - cpl) / avg_cpl) * 100  # Positive means better than avg
        if cpl_vs_avg > 30:
            score += 25
        elif cpl_vs_avg > 15:
            score += 15
        elif cpl_vs_avg > 0:
            score += 8
        elif cpl_vs_avg > -30:
            score -= 5
        else:
            score -= 15
    else:
        cpl_vs_avg = 0

    # Clamp score to 0-100
    score = max(0, min(100, score))

    return score, ctr_vs_avg, cpl_vs_avg


# ---------------------------------------------------------------------------
# Fix 2: account-specific learned weights from ml_visual_patterns
# ---------------------------------------------------------------------------

def load_learned_weights(db, account_id: str) -> Dict[Tuple[str, str], Tuple[float, float, int]]:
    """Fetch ml_visual_patterns rows for an account.

    Returns a dict mapping (pattern_type, pattern_name) -> (lift_percentage,
    confidence_score, sample_size). Empty dict if the account has no rows
    yet (newer tenant, first grading run, etc.) — callers should fall back
    to the static rubric in that case.
    """
    rows = db.execute(text("""
        SELECT pattern_type, pattern_name, lift_percentage,
               confidence_score, sample_size
        FROM ml_visual_patterns
        WHERE account_id = :account_id
    """), {"account_id": account_id}).fetchall()
    return {
        (r.pattern_type, r.pattern_name): (
            float(r.lift_percentage) if r.lift_percentage is not None else 0.0,
            float(r.confidence_score) if r.confidence_score is not None else 0.0,
            int(r.sample_size) if r.sample_size is not None else 0,
        )
        for r in rows
    }


def _has_trustworthy_weights(weights: Dict[Tuple[str, str], Tuple[float, float, int]]) -> bool:
    """A weights dict is usable only when at least one row meets the
    confidence + sample threshold. Below that we fall back to the static
    rubric so we don't penalize a brand-new account with random noise."""
    return any(
        n >= LEARNED_MIN_SAMPLE and c >= LEARNED_MIN_CONFIDENCE
        for (_l, c, n) in weights.values()
    )


def calculate_visual_score_learned(
    features: dict,
    weights: Dict[Tuple[str, str], Tuple[float, float, int]],
) -> Tuple[float, List[str], List[str]]:
    """Per-account visual score: replace fixed +/- points with learned lifts.

    Each ml_visual_patterns row is `pattern_type/pattern_name` with a
    `lift_percentage` and `confidence_score`. We use `lift * confidence`
    (in points, capped at ±15) instead of the hard-coded constants in
    `calculate_visual_score`. Reasoning: an account whose audience has
    `face/has_faces lift=+64%, confidence=1.0` rewards faces +9.6 points;
    an account where `professional` actually drags performance penalizes it
    instead of adding the static +10.

    Falls back to the static rubric if `weights` is empty or untrustworthy.
    """
    if not _has_trustworthy_weights(weights):
        return calculate_visual_score(features)

    score = 50.0
    positive_patterns: List[str] = []
    negative_patterns: List[str] = []

    # Map features → (pattern_type, pattern_name) tuples to look up.
    # Mirror the shapes the producer writes in `update_visual_pattern_weights`.
    candidate_patterns: List[Tuple[str, str, bool]] = []  # (type, name, present?)

    # Faces / people
    if features.get('has_faces'):
        candidate_patterns.append(('face', 'has_faces', True))
    if features.get('has_people'):
        candidate_patterns.append(('face', 'has_people', True))

    # Mood
    mood = (features.get('mood') or '').lower()
    if mood:
        candidate_patterns.append(('mood', mood, True))

    # Image quality
    quality = (features.get('image_quality') or '').lower()
    if quality:
        candidate_patterns.append(('quality', quality, True))

    # Text
    text_amount = (features.get('text_amount') or '').lower()
    if text_amount:
        candidate_patterns.append(('text', text_amount, True))

    # Composition
    layout = (features.get('layout_type') or '').lower()
    if layout:
        candidate_patterns.append(('composition', layout, True))
    if features.get('has_logo'):
        candidate_patterns.append(('composition', 'has_logo', True))

    # Color
    color_temp = (features.get('color_temperature') or '').lower()
    if color_temp:
        candidate_patterns.append(('color', color_temp, True))

    for pattern_type, pattern_name, _present in candidate_patterns:
        row = weights.get((pattern_type, pattern_name))
        if not row:
            continue
        lift, confidence, sample_size = row
        if sample_size < LEARNED_MIN_SAMPLE or confidence < LEARNED_MIN_CONFIDENCE:
            continue
        # Translate lift (% delta in top-vs-bottom) into score points.
        # Lift % is unbounded in theory but in practice rarely exceeds ±80.
        # Multiplying by confidence (0-1) damps low-evidence rows.
        # Cap each pattern's contribution at ±15 so no single feature dominates.
        contribution = max(-15.0, min(15.0, lift * confidence * 0.25))
        score += contribution
        label = f"'{pattern_name}' ({pattern_type})"
        if lift > 5:
            positive_patterns.append(
                f"{label} — +{lift:.0f}% lift on this account (conf {confidence:.2f})"
            )
        elif lift < -5:
            negative_patterns.append(
                f"{label} — {lift:.0f}% drag on this account (conf {confidence:.2f})"
            )

    score = max(0.0, min(100.0, score))
    return score, positive_patterns, negative_patterns


# ---------------------------------------------------------------------------
# Fix 3: blend visual vs performance scores based on impressions volume
# ---------------------------------------------------------------------------

def perf_weight_for_impressions(impressions: int) -> float:
    """Sigmoid: returns the weight performance_score should carry in the blend.

    - impressions = 0     → PERF_WEIGHT_FLOOR (0.40) [grading is skipped earlier]
    - impressions = 2k    → midpoint (~0.55)
    - impressions = 10k+  → PERF_WEIGHT_CEIL (0.70)

    Smoothly interpolates so we don't have step-function cliffs that flip
    grades unpredictably as impressions roll in.
    """
    if impressions <= 0:
        return PERF_WEIGHT_FLOOR
    raw = 1.0 / (1.0 + math.exp(-PERF_BLEND_SLOPE * (impressions - PERF_BLEND_CENTER)))
    span = PERF_WEIGHT_CEIL - PERF_WEIGHT_FLOOR
    return PERF_WEIGHT_FLOOR + span * raw


def blend_overall_score(visual_score: float, performance_score: float, impressions: int) -> float:
    """Combine the two scores using an impressions-weighted blend.

    Replaces the old `(visual * 0.6) + (performance * 0.4)` constant blend.
    Honors the producer's original TODO at the call site:
        '60% visual, 40% performance for now. As we get more data,
         performance should weight more.'
    """
    perf_w = perf_weight_for_impressions(impressions)
    visual_w = 1.0 - perf_w
    return (visual_score * visual_w) + (performance_score * perf_w)


@shared_task(name='app.workers.visual_grading_tasks.analyze_new_images')
def analyze_new_images() -> dict:
    """
    Analyze any new images in S3 that haven't been analyzed yet.
    This runs daily to pick up any new ad creatives.
    """
    logger.info("Starting analysis of new images")

    db = get_unscoped_session()
    s3_client = get_s3_client()

    try:
        # Get already analyzed image hashes
        result = db.execute(text("SELECT image_hash FROM ml_image_features"))
        analyzed_hashes = {row[0] for row in result.fetchall()}

        # List all images in S3
        paginator = s3_client.get_paginator('list_objects_v2')

        # Get account prefixes
        prefix_result = s3_client.list_objects_v2(
            Bucket=S3_BUCKET_NAME,
            Prefix='images/',
            Delimiter='/'
        )
        account_prefixes = [p['Prefix'] for p in prefix_result.get('CommonPrefixes', [])]

        new_images = []
        for account_prefix in account_prefixes:
            account_id = account_prefix.rstrip('/').split('/')[-1]

            for page in paginator.paginate(Bucket=S3_BUCKET_NAME, Prefix=account_prefix):
                for obj in page.get('Contents', []):
                    key = obj['Key']
                    if not key.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                        continue

                    filename = key.split('/')[-1]
                    image_hash = filename.rsplit('.', 1)[0]

                    if image_hash not in analyzed_hashes:
                        new_images.append((account_id, image_hash, key))

        logger.info(f"Found {len(new_images)} new images to analyze")

        if not new_images:
            return {"status": "success", "new_images_analyzed": 0}

        # Analyze new images
        import asyncio

        async def analyze_batch():
            success = 0
            errors = 0

            for account_id, image_hash, s3_key in new_images:
                try:
                    image_url = get_presigned_url(s3_client, S3_BUCKET_NAME, s3_key)
                    result = await analyze_image_from_url(image_url)

                    if result.get("success"):
                        features = flatten_analysis_to_features(result)

                        db.execute(text("""
                            INSERT INTO ml_image_features (
                                account_id, image_hash,
                                dominant_colors, color_temperature, contrast_level, brightness,
                                has_people, people_count, has_faces, face_count, emotions, demographics,
                                has_text_overlay, text_amount, text_readability, text_content,
                                main_subject, objects_detected, scene_type,
                                image_style, image_quality, mood, visual_complexity,
                                layout_type, focal_point, whitespace_amount,
                                has_logo, logo_position, brand_colors_present,
                                raw_analysis, analysis_model, analysis_confidence,
                                analyzed_at
                            ) VALUES (
                                :account_id, :image_hash,
                                :dominant_colors, :color_temperature, :contrast_level, :brightness,
                                :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                                :has_text_overlay, :text_amount, :text_readability, :text_content,
                                :main_subject, :objects_detected, :scene_type,
                                :image_style, :image_quality, :mood, :visual_complexity,
                                :layout_type, :focal_point, :whitespace_amount,
                                :has_logo, :logo_position, :brand_colors_present,
                                :raw_analysis, :analysis_model, :analysis_confidence,
                                NOW()
                            )
                            ON CONFLICT (account_id, image_hash) DO UPDATE SET
                                raw_analysis = EXCLUDED.raw_analysis,
                                analyzed_at = NOW()
                        """), {**features, "account_id": account_id, "image_hash": image_hash})
                        db.commit()
                        success += 1
                    else:
                        errors += 1

                except Exception as e:
                    logger.error(f"Error analyzing image {image_hash}: {e}")
                    errors += 1

            return success, errors

        success, errors = asyncio.run(analyze_batch())

        logger.info(f"Analyzed {success} new images, {errors} errors")
        return {"status": "success", "new_images_analyzed": success, "errors": errors}

    except Exception as e:
        logger.error(f"Error in analyze_new_images: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


@shared_task(name='app.workers.visual_grading_tasks.grade_all_ads')
def grade_all_ads() -> dict:
    """
    Grade all active ads based on visual analysis and performance metrics.
    Runs daily to update grades with latest performance data.
    """
    logger.info("Starting daily ad grading")

    db = get_unscoped_session()

    try:
        # Get all accounts
        accounts = db.execute(text("""
            SELECT DISTINCT account_id FROM meta_ads_ads
        """)).fetchall()

        total_graded = 0
        total_errors = 0

        for (account_id,) in accounts:
            logger.info(f"Grading ads for account {account_id}")

            # Get account averages for CTR and CPL
            # Extract leads from actions JSONB - check multiple lead action types
            avg_result = db.execute(text("""
                WITH lead_data AS (
                    SELECT
                        account_id,
                        impressions,
                        clicks,
                        spend,
                        COALESCE(
                            (SELECT SUM((elem->>'value')::int)
                             FROM jsonb_array_elements(actions) elem
                             WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead', 'offline_conversion.lead')
                            ), 0
                        ) as leads
                    FROM meta_ads_insights_daily
                    WHERE account_id = :account_id
                    AND date >= CURRENT_DATE - INTERVAL '30 days'
                    AND actions IS NOT NULL
                    AND jsonb_typeof(actions) = 'array'
                )
                SELECT
                    AVG(CASE WHEN clicks > 0 AND impressions > 0
                        THEN clicks::float / impressions ELSE NULL END) as avg_ctr,
                    SUM(spend) as total_spend,
                    SUM(leads) as total_leads,
                    CASE WHEN SUM(leads) > 0
                        THEN SUM(spend) / SUM(leads)
                        ELSE NULL END as avg_cpl
                FROM lead_data
            """), {"account_id": account_id}).fetchone()

            avg_ctr = float(avg_result[0]) if avg_result[0] else 0.02  # Default 2% CTR
            avg_cpl = float(avg_result[3]) if avg_result[3] else None  # Use actual CPL if available

            # Fix 2: Load account-specific learned weights ONCE per account.
            # Used by calculate_visual_score_learned() in the inner loop.
            # Empty / low-confidence → falls back to the static rubric.
            learned_weights = load_learned_weights(db, account_id)

            # Get all ads with their images and performance (including leads from actions)
            ads = db.execute(text("""
                WITH ad_leads AS (
                    SELECT
                        ad_id,
                        SUM(impressions) as impressions,
                        SUM(clicks) as clicks,
                        SUM(spend) as spend,
                        SUM(
                            COALESCE(
                                (SELECT SUM((elem->>'value')::int)
                                 FROM jsonb_array_elements(actions) elem
                                 WHERE elem->>'action_type' IN ('lead', 'onsite_web_lead', 'offline_conversion.lead')
                                ), 0
                            )
                        ) as leads
                    FROM meta_ads_insights_daily
                    WHERE account_id = :account_id
                    AND date >= CURRENT_DATE - INTERVAL '30 days'
                    AND (actions IS NULL OR jsonb_typeof(actions) = 'array')
                    GROUP BY ad_id
                )
                SELECT
                    a.ad_id,
                    a.account_id,
                    c.image_hash,
                    COALESCE(l.impressions, 0) as impressions,
                    COALESCE(l.clicks, 0) as clicks,
                    COALESCE(l.spend, 0) as spend,
                    COALESCE(l.leads, 0) as leads
                FROM meta_ads_ads a
                LEFT JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                LEFT JOIN ad_leads l ON a.ad_id = l.ad_id
                WHERE a.account_id = :account_id
            """), {"account_id": account_id}).fetchall()

            for ad in ads:
                try:
                    ad_id = ad[0]
                    account_id = ad[1]
                    image_hash = ad[2]
                    impressions = int(ad[3]) if ad[3] else 0
                    clicks = int(ad[4]) if ad[4] else 0
                    spend = float(ad[5]) if ad[5] else 0.0
                    leads = int(ad[6]) if ad[6] else 0

                    # Fix 1: Skip ads with zero impressions entirely.
                    # ~73% of historical F grades were ads that never ran —
                    # the performance score was punishing them for a -100%
                    # CTR vs avg that's actually "no data," not "underperforming."
                    # Skipping here leaves their row absent from ad_grades; the
                    # dashboard treats missing grades as "Unrated" rather than F.
                    if impressions < MIN_IMPRESSIONS_TO_GRADE:
                        continue

                    # Calculate CTR and CPL
                    ctr = clicks / impressions if impressions > 0 else 0
                    cpl = spend / leads if leads > 0 else None  # Actual CPL from leads data

                    # Get visual features if we have the image
                    visual_score = 50.0
                    positive_patterns = []
                    negative_patterns = []

                    if image_hash:
                        features_result = db.execute(text("""
                            SELECT
                                has_faces, face_count, has_people,
                                mood, image_quality, text_amount, text_readability,
                                layout_type, whitespace_amount, has_logo,
                                color_temperature, brightness
                            FROM ml_image_features
                            WHERE image_hash = :image_hash
                        """), {"image_hash": image_hash}).fetchone()

                        if features_result:
                            features = {
                                'has_faces': features_result[0],
                                'face_count': features_result[1],
                                'has_people': features_result[2],
                                'mood': features_result[3],
                                'image_quality': features_result[4],
                                'text_amount': features_result[5],
                                'text_readability': features_result[6],
                                'layout_type': features_result[7],
                                'whitespace_amount': features_result[8],
                                'has_logo': features_result[9],
                                'color_temperature': features_result[10],
                                'brightness': features_result[11]
                            }
                            # Fix 2: prefer per-account learned weights when we
                            # have trustworthy ml_visual_patterns rows. Falls
                            # back to the static rubric otherwise.
                            visual_score, positive_patterns, negative_patterns = (
                                calculate_visual_score_learned(features, learned_weights)
                            )

                    # Calculate performance score
                    # Pass actual CPL if available, otherwise use account average for comparison
                    ad_cpl_for_scoring = cpl if cpl is not None else avg_cpl
                    performance_score, ctr_vs_avg, cpl_vs_avg = calculate_performance_score(
                        ctr, ad_cpl_for_scoring, avg_ctr, avg_cpl
                    )

                    # Fix 3: blend visual vs performance scores by impressions.
                    # Brand-new ads stay visual-heavy (~60/40); battle-tested
                    # ads flip to performance-heavy (~30/70). See
                    # perf_weight_for_impressions() for the curve.
                    overall_score = blend_overall_score(visual_score, performance_score, impressions)
                    overall_grade = score_to_grade(overall_score)

                    # Generate recommendations
                    recommendations = []
                    if not positive_patterns:
                        recommendations.append("Consider adding human faces to build trust")
                    if 'Heavy text' in str(negative_patterns):
                        recommendations.append("Reduce text overlay for cleaner design")
                    if 'Low quality' in str(negative_patterns):
                        recommendations.append("Use higher resolution, professional imagery")
                    if performance_score < 50:
                        recommendations.append("Performance below average - test new creative variants")

                    # Insert or update grade
                    db.execute(text("""
                        INSERT INTO ad_grades (
                            account_id, ad_id, image_hash,
                            overall_grade, overall_score,
                            visual_score, performance_score,
                            positive_patterns, negative_patterns,
                            strengths, weaknesses, recommendations,
                            current_ctr, current_cpl, current_spend,
                            current_leads, current_impressions,
                            ctr_vs_avg, cpl_vs_avg,
                            grading_model, grade_date
                        ) VALUES (
                            :account_id, :ad_id, :image_hash,
                            :overall_grade, :overall_score,
                            :visual_score, :performance_score,
                            :positive_patterns, :negative_patterns,
                            :strengths, :weaknesses, :recommendations,
                            :current_ctr, :current_cpl, :current_spend,
                            :current_leads, :current_impressions,
                            :ctr_vs_avg, :cpl_vs_avg,
                            :grading_model, CURRENT_DATE
                        )
                        ON CONFLICT (account_id, ad_id, grade_date) DO UPDATE SET
                            overall_grade = EXCLUDED.overall_grade,
                            overall_score = EXCLUDED.overall_score,
                            visual_score = EXCLUDED.visual_score,
                            performance_score = EXCLUDED.performance_score,
                            positive_patterns = EXCLUDED.positive_patterns,
                            negative_patterns = EXCLUDED.negative_patterns,
                            current_ctr = EXCLUDED.current_ctr,
                            current_cpl = EXCLUDED.current_cpl,
                            current_spend = EXCLUDED.current_spend,
                            current_leads = EXCLUDED.current_leads,
                            current_impressions = EXCLUDED.current_impressions,
                            ctr_vs_avg = EXCLUDED.ctr_vs_avg,
                            cpl_vs_avg = EXCLUDED.cpl_vs_avg,
                            updated_at = NOW()
                    """), {
                        "account_id": account_id,
                        "ad_id": ad_id,
                        "image_hash": image_hash,
                        "overall_grade": overall_grade,
                        "overall_score": overall_score,
                        "visual_score": visual_score,
                        "performance_score": performance_score,
                        "positive_patterns": json.dumps(positive_patterns),
                        "negative_patterns": json.dumps(negative_patterns),
                        "strengths": json.dumps(positive_patterns[:3] if positive_patterns else []),
                        "weaknesses": json.dumps(negative_patterns[:3] if negative_patterns else []),
                        "recommendations": json.dumps(recommendations[:3] if recommendations else []),
                        "current_ctr": ctr,
                        "current_cpl": cpl,
                        "current_spend": spend,
                        "current_leads": leads,
                        "current_impressions": impressions,
                        "ctr_vs_avg": ctr_vs_avg,
                        "cpl_vs_avg": cpl_vs_avg,
                        "grading_model": "visual_v1"
                    })

                    total_graded += 1

                except Exception as e:
                    logger.error(f"Error grading ad {ad_id}: {e}")
                    total_errors += 1

            db.commit()

        logger.info(f"Graded {total_graded} ads, {total_errors} errors")
        return {"status": "success", "ads_graded": total_graded, "errors": total_errors}

    except Exception as e:
        logger.error(f"Error in grade_all_ads: {e}")
        db.rollback()
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


@shared_task(name='app.workers.visual_grading_tasks.update_visual_pattern_weights')
def update_visual_pattern_weights() -> dict:
    """
    Calculate learned pattern weights per account from graded ads.
    Populates ml_visual_patterns table so recommendations adapt to real data.
    """
    import math
    logger.info("Starting visual pattern weight calculation")
    db = get_unscoped_session()

    # Feature checks: (pattern_type, pattern_name, SQL condition on ml_image_features alias 'f')
    FEATURE_CHECKS = [
        ("face", "has_faces", "f.has_faces = TRUE"),
        ("face", "has_people", "f.has_people = TRUE"),
        ("mood", "hopeful", "f.mood = 'hopeful'"),
        ("mood", "warm", "f.mood = 'warm'"),
        ("mood", "inspiring", "f.mood = 'inspiring'"),
        ("mood", "professional", "f.mood = 'professional'"),
        ("mood", "calm", "f.mood = 'calm'"),
        ("quality", "professional", "f.image_quality = 'professional'"),
        ("quality", "high", "f.image_quality = 'high'"),
        ("text", "minimal", "f.text_amount = 'minimal'"),
        ("text", "heavy", "f.text_amount = 'heavy'"),
        ("composition", "has_logo", "f.has_logo = TRUE"),
        ("color", "warm", "f.color_temperature = 'warm'"),
    ]

    try:
        accounts = db.execute(text("SELECT DISTINCT account_id FROM ad_grades")).fetchall()
        accounts_processed = 0
        patterns_written = 0

        for (account_id,) in accounts:
            # Get latest grade_date for this account
            latest = db.execute(text(
                "SELECT MAX(grade_date) FROM ad_grades WHERE account_id = :aid"
            ), {"aid": account_id}).scalar()
            if not latest:
                continue

            for ptype, pname, condition in FEATURE_CHECKS:
                row = db.execute(text(f"""
                    SELECT
                        COUNT(*) FILTER (WHERE g.overall_grade IN ('A','B')) AS top_total,
                        COUNT(*) FILTER (WHERE g.overall_grade IN ('A','B') AND {condition}) AS top_with,
                        COUNT(*) FILTER (WHERE g.overall_grade IN ('D','F')) AS bottom_total,
                        COUNT(*) FILTER (WHERE g.overall_grade IN ('D','F') AND {condition}) AS bottom_with,
                        AVG(g.current_cpl) FILTER (WHERE {condition}) AS avg_cpl_with,
                        AVG(g.current_cpl) FILTER (WHERE NOT ({condition})) AS avg_cpl_without,
                        AVG(g.current_ctr) FILTER (WHERE {condition}) AS avg_ctr_with,
                        AVG(g.current_ctr) FILTER (WHERE NOT ({condition})) AS avg_ctr_without,
                        COUNT(*) AS total_sample
                    FROM ad_grades g
                    LEFT JOIN ml_image_features f
                        ON g.image_hash = f.image_hash AND g.account_id = f.account_id
                    WHERE g.account_id = :aid AND g.grade_date = :gd
                """), {"aid": account_id, "gd": latest}).first()

                if not row or not row.total_sample:
                    continue

                top_pct = (row.top_with / row.top_total * 100) if row.top_total > 0 else 0
                bottom_pct = (row.bottom_with / row.bottom_total * 100) if row.bottom_total > 0 else 0
                lift = top_pct - bottom_pct
                sample = row.total_sample
                confidence = 1.0 / (1.0 + math.exp(-0.15 * (sample - 10)))

                # Build human-readable insight
                insight = (
                    f"{top_pct:.0f}% of A/B-grade ads have {pname} vs "
                    f"{bottom_pct:.0f}% of D/F-grade ads ({lift:+.0f}% lift)"
                )
                rec = ""
                if lift > 20:
                    rec = f"Strong signal: use {pname} in creatives for this account"
                elif lift > 5:
                    rec = f"Moderate signal: consider using {pname}"
                elif lift < -10:
                    rec = f"Avoid {pname} — correlated with lower performance"

                db.execute(text("""
                    INSERT INTO ml_visual_patterns
                        (account_id, pattern_type, pattern_name,
                         top_performer_percentage, bottom_performer_percentage, lift_percentage,
                         avg_cpl_with_pattern, avg_cpl_without_pattern,
                         avg_ctr_with_pattern, avg_ctr_without_pattern,
                         sample_size, confidence_score, insight_text, recommendation,
                         updated_at)
                    VALUES
                        (:aid, :ptype, :pname,
                         :top_pct, :bottom_pct, :lift,
                         :cpl_with, :cpl_without,
                         :ctr_with, :ctr_without,
                         :sample, :confidence, :insight, :rec,
                         NOW())
                    ON CONFLICT (account_id, pattern_type, pattern_name)
                    DO UPDATE SET
                        top_performer_percentage = EXCLUDED.top_performer_percentage,
                        bottom_performer_percentage = EXCLUDED.bottom_performer_percentage,
                        lift_percentage = EXCLUDED.lift_percentage,
                        avg_cpl_with_pattern = EXCLUDED.avg_cpl_with_pattern,
                        avg_cpl_without_pattern = EXCLUDED.avg_cpl_without_pattern,
                        avg_ctr_with_pattern = EXCLUDED.avg_ctr_with_pattern,
                        avg_ctr_without_pattern = EXCLUDED.avg_ctr_without_pattern,
                        sample_size = EXCLUDED.sample_size,
                        confidence_score = EXCLUDED.confidence_score,
                        insight_text = EXCLUDED.insight_text,
                        recommendation = EXCLUDED.recommendation,
                        updated_at = NOW()
                """), {
                    "aid": account_id, "ptype": ptype, "pname": pname,
                    "top_pct": top_pct, "bottom_pct": bottom_pct, "lift": lift,
                    "cpl_with": row.avg_cpl_with, "cpl_without": row.avg_cpl_without,
                    "ctr_with": row.avg_ctr_with, "ctr_without": row.avg_ctr_without,
                    "sample": sample, "confidence": confidence,
                    "insight": insight, "rec": rec,
                })
                patterns_written += 1

            accounts_processed += 1

        db.commit()
        logger.info(f"Pattern weights updated: {accounts_processed} accounts, {patterns_written} patterns")
        return {"status": "success", "accounts_processed": accounts_processed, "patterns_written": patterns_written}

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update pattern weights: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


@shared_task(name='app.workers.visual_grading_tasks.daily_visual_analysis_and_grading')
def daily_visual_analysis_and_grading() -> dict:
    """
    Main daily task that runs both image analysis and grading.
    """
    logger.info("Starting daily visual analysis and grading")

    # First, analyze any new images
    analysis_result = analyze_new_images()

    # Then, grade all ads
    grading_result = grade_all_ads()

    # Finally, update learned pattern weights
    weights_result = update_visual_pattern_weights()

    return {
        "status": "success",
        "analysis": analysis_result,
        "grading": grading_result,
        "pattern_weights": weights_result,
        "completed_at": datetime.now().isoformat()
    }
