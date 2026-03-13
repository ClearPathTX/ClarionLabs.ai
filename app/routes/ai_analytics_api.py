"""
AI Analytics API - Visual Pattern Analysis for Ad Creatives

Endpoints for analyzing ad images with Claude Vision and discovering
patterns that correlate with performance.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional
from datetime import datetime, timedelta
from loguru import logger
import json

from app.db.session import get_db, SessionLocal, activate_rls
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.services.vision_analyzer import (
    analyze_image_from_url,
    flatten_analysis_to_features,
    analyze_and_compare_images,
    analyze_video_creative,
    flatten_video_analysis_to_features,
)
from app.services.s3_meta_media import get_image_url, list_account_media, get_thumbnail_url_cached
from app.schemas.meta_jsonb import extract_video_metric_value, extract_leads_from_actions
from app.models.sqlalchemy_models import MetaAdsVideo
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/ai", tags=["AI Analytics"])


@router.get("/analyze-image/{account_id}/{image_hash}")
async def analyze_single_image(
    request: Request,
    account_id: str,
    image_hash: str,
    force_refresh: bool = Query(False, description="Re-analyze even if already done"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS))
):
    """
    Analyze a single ad image using Claude Vision.

    Returns visual features extracted from the image.
    """
    try:
        # Check if already analyzed
        if not force_refresh:
            existing = db.execute(text("""
                SELECT * FROM ml_image_features
                WHERE account_id = :account_id AND image_hash = :image_hash
                AND organization_id = :org_id
            """), {"account_id": account_id, "image_hash": image_hash, "org_id": ctx.org_id}).fetchone()

            if existing:
                return {
                    "status": "cached",
                    "image_hash": image_hash,
                    "analyzed_at": existing.analyzed_at.isoformat() if existing.analyzed_at else None,
                    "features": {
                        "colors": {
                            "dominant": json.loads(existing.dominant_colors) if existing.dominant_colors else [],
                            "temperature": existing.color_temperature,
                            "contrast": existing.contrast_level,
                            "brightness": existing.brightness
                        },
                        "people": {
                            "has_people": existing.has_people,
                            "count": existing.people_count,
                            "has_faces": existing.has_faces,
                            "face_count": existing.face_count,
                            "emotions": json.loads(existing.emotions) if existing.emotions else [],
                            "demographics": json.loads(existing.demographics) if existing.demographics else {}
                        },
                        "text_overlay": {
                            "has_text": existing.has_text_overlay,
                            "amount": existing.text_amount,
                            "readability": existing.text_readability
                        },
                        "style": {
                            "type": existing.image_style,
                            "quality": existing.image_quality,
                            "mood": existing.mood,
                            "complexity": existing.visual_complexity
                        },
                        "composition": {
                            "layout": existing.layout_type,
                            "focal_point": existing.focal_point,
                            "whitespace": existing.whitespace_amount
                        },
                        "content": {
                            "main_subject": existing.main_subject,
                            "objects": json.loads(existing.objects_detected) if existing.objects_detected else [],
                            "scene_type": existing.scene_type
                        },
                        "branding": {
                            "has_logo": existing.has_logo,
                            "logo_position": existing.logo_position
                        }
                    },
                    "performance": {
                        "avg_cpl": existing.avg_cpl,
                        "avg_ctr": existing.avg_ctr,
                        "total_leads": existing.total_leads,
                        "ads_using_image": existing.ads_using_image
                    }
                }

        # Get presigned URL for image
        image_url = None
        for ext in ['jpg', 'png', 'gif']:
            url = get_image_url(account_id, image_hash, ext)
            if url:
                image_url = url
                break

        if not image_url:
            raise HTTPException(status_code=404, detail="Image not found in S3")

        # Analyze with Claude Vision
        result = await analyze_image_from_url(image_url)

        if not result.get("success"):
            raise HTTPException(status_code=500, detail=f"Analysis failed: {result.get('error')}")

        # Get performance data for this image
        perf_result = db.execute(text("""
            SELECT
                AVG(i.cpl) as avg_cpl,
                AVG(i.ctr) as avg_ctr,
                SUM(i.spend) as total_spend,
                SUM(i.impressions) as total_impressions,
                SUM(i.clicks) as total_clicks,
                SUM(i.leads) as total_leads,
                COUNT(DISTINCT a.ad_id) as ads_using_image
            FROM meta_ads_insights i
            JOIN meta_ads_ads a ON i.ad_id = a.ad_id
            JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
            WHERE c.image_hash = :image_hash
            AND c.account_id = :account_id
            AND c.organization_id = :org_id
        """), {"image_hash": image_hash, "account_id": account_id, "org_id": ctx.org_id}).fetchone()

        # Flatten for storage
        features = flatten_analysis_to_features(result)

        # Add performance data
        if perf_result:
            features["avg_cpl"] = float(perf_result.avg_cpl) if perf_result.avg_cpl else None
            features["avg_ctr"] = float(perf_result.avg_ctr) if perf_result.avg_ctr else None
            features["total_spend"] = float(perf_result.total_spend) if perf_result.total_spend else None
            features["total_impressions"] = int(perf_result.total_impressions) if perf_result.total_impressions else None
            features["total_clicks"] = int(perf_result.total_clicks) if perf_result.total_clicks else None
            features["total_leads"] = int(perf_result.total_leads) if perf_result.total_leads else None
            features["ads_using_image"] = int(perf_result.ads_using_image) if perf_result.ads_using_image else None

        # Store in database (upsert)
        db.execute(text("""
            INSERT INTO ml_image_features (
                organization_id, account_id, image_hash,
                dominant_colors, color_temperature, contrast_level, brightness,
                has_people, people_count, has_faces, face_count, emotions, demographics,
                has_text_overlay, text_amount, text_readability, text_content,
                main_subject, objects_detected, scene_type,
                image_style, image_quality, mood, visual_complexity,
                layout_type, focal_point, whitespace_amount,
                has_logo, logo_position, brand_colors_present,
                raw_analysis, analysis_model, analysis_confidence,
                avg_cpl, avg_ctr, total_spend, total_impressions, total_clicks, total_leads, ads_using_image,
                analyzed_at, updated_at
            ) VALUES (
                :org_id, :account_id, :image_hash,
                :dominant_colors, :color_temperature, :contrast_level, :brightness,
                :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                :has_text_overlay, :text_amount, :text_readability, :text_content,
                :main_subject, :objects_detected, :scene_type,
                :image_style, :image_quality, :mood, :visual_complexity,
                :layout_type, :focal_point, :whitespace_amount,
                :has_logo, :logo_position, :brand_colors_present,
                :raw_analysis, :analysis_model, :analysis_confidence,
                :avg_cpl, :avg_ctr, :total_spend, :total_impressions, :total_clicks, :total_leads, :ads_using_image,
                NOW(), NOW()
            )
            ON CONFLICT (account_id, image_hash) DO UPDATE SET
                dominant_colors = EXCLUDED.dominant_colors,
                color_temperature = EXCLUDED.color_temperature,
                contrast_level = EXCLUDED.contrast_level,
                brightness = EXCLUDED.brightness,
                has_people = EXCLUDED.has_people,
                people_count = EXCLUDED.people_count,
                has_faces = EXCLUDED.has_faces,
                face_count = EXCLUDED.face_count,
                emotions = EXCLUDED.emotions,
                demographics = EXCLUDED.demographics,
                has_text_overlay = EXCLUDED.has_text_overlay,
                text_amount = EXCLUDED.text_amount,
                text_readability = EXCLUDED.text_readability,
                text_content = EXCLUDED.text_content,
                main_subject = EXCLUDED.main_subject,
                objects_detected = EXCLUDED.objects_detected,
                scene_type = EXCLUDED.scene_type,
                image_style = EXCLUDED.image_style,
                image_quality = EXCLUDED.image_quality,
                mood = EXCLUDED.mood,
                visual_complexity = EXCLUDED.visual_complexity,
                layout_type = EXCLUDED.layout_type,
                focal_point = EXCLUDED.focal_point,
                whitespace_amount = EXCLUDED.whitespace_amount,
                has_logo = EXCLUDED.has_logo,
                logo_position = EXCLUDED.logo_position,
                brand_colors_present = EXCLUDED.brand_colors_present,
                raw_analysis = EXCLUDED.raw_analysis,
                analysis_model = EXCLUDED.analysis_model,
                avg_cpl = EXCLUDED.avg_cpl,
                avg_ctr = EXCLUDED.avg_ctr,
                total_spend = EXCLUDED.total_spend,
                total_impressions = EXCLUDED.total_impressions,
                total_clicks = EXCLUDED.total_clicks,
                total_leads = EXCLUDED.total_leads,
                ads_using_image = EXCLUDED.ads_using_image,
                analyzed_at = NOW(),
                updated_at = NOW()
        """), {"org_id": ctx.org_id, "account_id": account_id, "image_hash": image_hash, **features})
        db.commit()

        return {
            "status": "analyzed",
            "image_hash": image_hash,
            "analyzed_at": datetime.now().isoformat(),
            "features": result.get("analysis", {}),
            "performance": {
                "avg_cpl": features.get("avg_cpl"),
                "avg_ctr": features.get("avg_ctr"),
                "total_leads": features.get("total_leads"),
                "ads_using_image": features.get("ads_using_image")
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error analyzing image {image_hash}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/analyze-video/{account_id}/{video_id}")
async def analyze_single_video(
    request: Request,
    account_id: str,
    video_id: str,
    days: int = Query(90, ge=7, le=365),
    force_refresh: bool = Query(False, description="Re-analyze even if already done"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS))
):
    """
    Analyze a single video ad creative using its thumbnail + engagement metrics.

    Returns visual features from thumbnail analysis combined with video
    engagement rates (hook, completion, thruplay) from actual viewer data.
    """
    try:
        # Check cache
        if not force_refresh:
            existing = db.execute(text("""
                SELECT * FROM ml_video_features
                WHERE account_id = :account_id AND video_id = :video_id
                AND organization_id = :org_id
            """), {"account_id": account_id, "video_id": video_id, "org_id": ctx.org_id}).fetchone()

            if existing:
                eff = json.loads(existing.raw_analysis).get("video_thumbnail_effectiveness", {}) if existing.raw_analysis else {}
                return {
                    "status": "cached",
                    "video_id": video_id,
                    "analyzed_at": existing.analyzed_at.isoformat() if existing.analyzed_at else None,
                    "video_engagement": {
                        "hook_rate": existing.hook_rate,
                        "midpoint_rate": existing.midpoint_rate,
                        "completion_rate": existing.completion_rate,
                        "thruplay_rate": existing.thruplay_rate,
                        "avg_watch_seconds": existing.avg_watch_seconds,
                        "total_impressions": existing.total_impressions,
                    },
                    "thumbnail_effectiveness": eff,
                    "performance": {
                        "avg_cpl": existing.avg_cpl,
                        "avg_ctr": existing.avg_ctr,
                        "total_leads": existing.total_leads,
                        "total_spend": existing.total_spend,
                        "ads_using_video": existing.ads_using_video,
                    },
                }

        # Get thumbnail presigned URL
        thumbnail_url = get_thumbnail_url_cached(account_id, video_id)
        if not thumbnail_url:
            raise HTTPException(status_code=404, detail="Video thumbnail not found in S3")

        # Aggregate engagement metrics from MetaAdsInsightsDaily (one pass — no SUM in SQL
        # because JSONB video metric columns can't be aggregated in SQL without unnesting)
        eng_result = db.execute(text("""
            SELECT
                d.impressions,
                d.spend,
                d.clicks,
                d.actions,
                d.video_p25_watched,
                d.video_p50_watched,
                d.video_p100_watched,
                d.video_thruplay,
                d.video_avg_time_watched
            FROM meta_ads_insights_daily d
            WHERE d.ad_id IN (
                SELECT a.ad_id FROM meta_ads_ads a
                WHERE a.video_id = :video_id AND a.account_id = :account_id
                AND a.organization_id = :org_id
            )
            AND d.organization_id = :org_id
            AND d.date >= NOW() - INTERVAL :days_interval
        """), {
            "video_id": video_id,
            "account_id": account_id,
            "org_id": ctx.org_id,
            "days_interval": f"{days} days",
        }).fetchall()

        # Aggregate all metrics across daily rows in Python
        total_impressions = 0
        total_spend = 0.0
        total_clicks = 0
        total_leads = 0
        total_p25 = 0.0
        total_p50 = 0.0
        total_p100 = 0.0
        total_thruplay = 0.0
        total_avg_watch_sum = 0.0
        row_count = 0

        for row in eng_result:
            total_impressions += int(row.impressions or 0)
            total_spend += float(row.spend or 0)
            total_clicks += int(row.clicks or 0)
            total_leads += extract_leads_from_actions(row.actions)
            total_p25 += extract_video_metric_value(row.video_p25_watched)
            total_p50 += extract_video_metric_value(row.video_p50_watched)
            total_p100 += extract_video_metric_value(row.video_p100_watched)
            total_thruplay += extract_video_metric_value(row.video_thruplay)
            total_avg_watch_sum += extract_video_metric_value(row.video_avg_time_watched)
            row_count += 1

        # Count distinct ads linked to this video
        ads_count_result = db.execute(text("""
            SELECT COUNT(DISTINCT a.ad_id) AS ads_using_video
            FROM meta_ads_ads a
            WHERE a.video_id = :video_id AND a.account_id = :account_id
            AND a.organization_id = :org_id
        """), {"video_id": video_id, "account_id": account_id, "org_id": ctx.org_id}).fetchone()
        ads_using_video = int(ads_count_result.ads_using_video or 0) if ads_count_result else 0

        video_engagement = {
            "hook_rate": total_p25 / total_impressions if total_impressions > 0 else 0.0,
            "midpoint_rate": total_p50 / total_impressions if total_impressions > 0 else 0.0,
            "completion_rate": total_p100 / total_impressions if total_impressions > 0 else 0.0,
            "thruplay_rate": total_thruplay / total_impressions if total_impressions > 0 else 0.0,
            "avg_watch_seconds": total_avg_watch_sum / row_count if row_count > 0 else 0.0,
            "total_impressions": total_impressions,
        }

        # Run Claude Vision on thumbnail
        result = await analyze_video_creative(thumbnail_url, video_engagement)
        if not result.get("success"):
            raise HTTPException(status_code=500, detail=f"Analysis failed: {result.get('error')}")

        features = flatten_video_analysis_to_features(result, video_engagement)

        # Merge aggregated performance into features
        features["total_spend"] = total_spend
        features["total_impressions"] = total_impressions
        features["total_clicks"] = total_clicks
        features["total_leads"] = total_leads
        features["ads_using_video"] = ads_using_video
        features["avg_ctr"] = (
            total_clicks / total_impressions * 100 if total_impressions > 0 else None
        )
        features["avg_cpl"] = (
            total_spend / total_leads if total_leads > 0 else None
        )

        # Upsert into ml_video_features
        db.execute(text("""
            INSERT INTO ml_video_features (
                organization_id, account_id, video_id,
                dominant_colors, color_temperature, contrast_level, brightness,
                has_people, people_count, has_faces, face_count, emotions, demographics,
                has_text_overlay, text_amount, text_readability, text_content,
                main_subject, objects_detected, scene_type,
                thumbnail_style, thumbnail_quality, mood, visual_complexity,
                layout_type, focal_point, whitespace_amount,
                has_logo, logo_position, brand_colors_present,
                hook_rate, midpoint_rate, completion_rate, thruplay_rate, avg_watch_seconds,
                raw_analysis, analysis_model, analysis_confidence,
                total_spend, total_impressions, total_clicks, total_leads, avg_cpl, avg_ctr, ads_using_video,
                analyzed_at, updated_at
            ) VALUES (
                :org_id, :account_id, :video_id,
                :dominant_colors, :color_temperature, :contrast_level, :brightness,
                :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                :has_text_overlay, :text_amount, :text_readability, :text_content,
                :main_subject, :objects_detected, :scene_type,
                :thumbnail_style, :thumbnail_quality, :mood, :visual_complexity,
                :layout_type, :focal_point, :whitespace_amount,
                :has_logo, :logo_position, :brand_colors_present,
                :hook_rate, :midpoint_rate, :completion_rate, :thruplay_rate, :avg_watch_seconds,
                :raw_analysis, :analysis_model, :analysis_confidence,
                :total_spend, :total_impressions, :total_clicks, :total_leads, :avg_cpl, :avg_ctr, :ads_using_video,
                NOW(), NOW()
            )
            ON CONFLICT (account_id, video_id) DO UPDATE SET
                dominant_colors = EXCLUDED.dominant_colors,
                color_temperature = EXCLUDED.color_temperature,
                contrast_level = EXCLUDED.contrast_level,
                brightness = EXCLUDED.brightness,
                has_people = EXCLUDED.has_people,
                people_count = EXCLUDED.people_count,
                has_faces = EXCLUDED.has_faces,
                face_count = EXCLUDED.face_count,
                emotions = EXCLUDED.emotions,
                demographics = EXCLUDED.demographics,
                has_text_overlay = EXCLUDED.has_text_overlay,
                text_amount = EXCLUDED.text_amount,
                text_readability = EXCLUDED.text_readability,
                text_content = EXCLUDED.text_content,
                main_subject = EXCLUDED.main_subject,
                objects_detected = EXCLUDED.objects_detected,
                scene_type = EXCLUDED.scene_type,
                thumbnail_style = EXCLUDED.thumbnail_style,
                thumbnail_quality = EXCLUDED.thumbnail_quality,
                mood = EXCLUDED.mood,
                visual_complexity = EXCLUDED.visual_complexity,
                layout_type = EXCLUDED.layout_type,
                focal_point = EXCLUDED.focal_point,
                whitespace_amount = EXCLUDED.whitespace_amount,
                has_logo = EXCLUDED.has_logo,
                logo_position = EXCLUDED.logo_position,
                brand_colors_present = EXCLUDED.brand_colors_present,
                hook_rate = EXCLUDED.hook_rate,
                midpoint_rate = EXCLUDED.midpoint_rate,
                completion_rate = EXCLUDED.completion_rate,
                thruplay_rate = EXCLUDED.thruplay_rate,
                avg_watch_seconds = EXCLUDED.avg_watch_seconds,
                raw_analysis = EXCLUDED.raw_analysis,
                analysis_model = EXCLUDED.analysis_model,
                total_spend = EXCLUDED.total_spend,
                total_impressions = EXCLUDED.total_impressions,
                total_clicks = EXCLUDED.total_clicks,
                total_leads = EXCLUDED.total_leads,
                avg_cpl = EXCLUDED.avg_cpl,
                avg_ctr = EXCLUDED.avg_ctr,
                ads_using_video = EXCLUDED.ads_using_video,
                analyzed_at = NOW(),
                updated_at = NOW()
        """), {"org_id": ctx.org_id, "account_id": account_id, "video_id": video_id, **features})
        db.commit()

        eff = result.get("analysis", {}).get("video_thumbnail_effectiveness", {})
        return {
            "status": "analyzed",
            "video_id": video_id,
            "analyzed_at": datetime.now().isoformat(),
            "video_engagement": video_engagement,
            "thumbnail_effectiveness": eff,
            "features": result.get("analysis", {}),
            "performance": {
                "avg_cpl": features.get("avg_cpl"),
                "avg_ctr": features.get("avg_ctr"),
                "total_spend": features.get("total_spend"),
                "total_leads": features.get("total_leads"),
                "ads_using_video": features.get("ads_using_video"),
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error analyzing video {video_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/discover-patterns/{account_id}")
async def discover_visual_patterns(
    request: Request,
    account_id: str,
    days: int = Query(90, ge=7, le=365),
    min_spend: float = Query(100, ge=0),
    media_type: str = Query("image", description="image|video|all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS))
):
    """
    Discover visual patterns that correlate with ad performance.

    Compares top performing creatives vs bottom performing creatives
    to identify what visual elements drive better results.
    Use media_type=video to analyze video thumbnails (split by thruplay rate).
    """
    try:
        # ------------------------------------------------------------------ #
        # VIDEO pattern discovery — split by thruplay rate                    #
        # ------------------------------------------------------------------ #
        if media_type == "video":
            vid_result = db.execute(text("""
                SELECT
                    a.video_id,
                    a.account_id,
                    COALESCE(SUM(d.spend), 0)      AS total_spend,
                    COALESCE(SUM(d.impressions), 0) AS total_impressions,
                    COUNT(DISTINCT a.ad_id)         AS ad_count
                FROM meta_ads_ads a
                JOIN meta_ads_insights_daily d ON d.ad_id = a.ad_id
                WHERE a.account_id = :account_id
                AND a.organization_id = :org_id
                AND a.video_id IS NOT NULL
                AND a.media_type = 'video'
                AND d.date >= NOW() - INTERVAL :days_interval
                GROUP BY a.video_id, a.account_id
                HAVING COALESCE(SUM(d.spend), 0) >= :min_spend
            """), {
                "account_id": account_id,
                "org_id": ctx.org_id,
                "days_interval": f"{days} days",
                "min_spend": min_spend,
            })
            all_videos = vid_result.fetchall()

            if len(all_videos) < 4:
                return {
                    "status": "insufficient_data",
                    "message": f"Need at least 4 videos with spend >= ${min_spend}. Found {len(all_videos)}.",
                    "account_id": account_id,
                    "media_type": "video",
                }

            # Get thruplay rates from ml_video_features cache if available
            vid_ids = [v.video_id for v in all_videos]
            cached_rates = {
                row.video_id: row.thruplay_rate
                for row in db.execute(text("""
                    SELECT video_id, thruplay_rate FROM ml_video_features
                    WHERE account_id = :account_id AND organization_id = :org_id
                    AND video_id = ANY(:vid_ids) AND thruplay_rate IS NOT NULL
                """), {
                    "account_id": account_id,
                    "org_id": ctx.org_id,
                    "vid_ids": vid_ids,
                }).fetchall()
            }

            # Sort by thruplay rate descending (higher = better hook)
            def sort_key(v):
                return cached_rates.get(v.video_id, 0.0)

            sorted_videos = sorted(all_videos, key=sort_key, reverse=True)
            split_point = len(sorted_videos) // 2
            top_vids = sorted_videos[:split_point]
            bottom_vids = sorted_videos[split_point:]

            top_urls = [u for v in top_vids[:5] if (u := get_thumbnail_url_cached(account_id, v.video_id))]
            bottom_urls = [u for v in bottom_vids[-5:] if (u := get_thumbnail_url_cached(account_id, v.video_id))]

            if len(top_urls) < 2 or len(bottom_urls) < 2:
                return {
                    "status": "insufficient_images",
                    "message": "Could not find enough video thumbnails in S3 for analysis",
                    "top_found": len(top_urls),
                    "bottom_found": len(bottom_urls),
                }

            comparison = await analyze_and_compare_images(top_urls, bottom_urls)
            patterns = comparison.get("comparison", {})

            if patterns and not patterns.get("error"):
                for pattern in patterns.get("key_differences", []):
                    db.execute(text("""
                        INSERT INTO ml_visual_patterns (
                            organization_id, account_id, pattern_type, pattern_name,
                            insight_text, recommendation,
                            sample_size, confidence_score,
                            created_at, updated_at
                        ) VALUES (
                            :org_id, :account_id, 'video_visual_difference', :pattern_name,
                            :insight, :recommendation,
                            :sample_size, 0.8,
                            NOW(), NOW()
                        )
                        ON CONFLICT (account_id, pattern_type, pattern_name) DO UPDATE SET
                            insight_text = EXCLUDED.insight_text,
                            recommendation = EXCLUDED.recommendation,
                            sample_size = EXCLUDED.sample_size,
                            updated_at = NOW()
                    """), {
                        "org_id": ctx.org_id,
                        "account_id": account_id,
                        "pattern_name": pattern.get("feature", "unknown")[:100],
                        "insight": f"Top: {pattern.get('top_performers', '')} vs Bottom: {pattern.get('bottom_performers', '')}",
                        "recommendation": pattern.get("recommendation", ""),
                        "sample_size": len(all_videos),
                    })
                db.commit()

            return {
                "status": "success",
                "account_id": account_id,
                "media_type": "video",
                "analysis_period_days": days,
                "videos_analyzed": {
                    "total": len(all_videos),
                    "top_performers": len(top_vids),
                    "bottom_performers": len(bottom_vids),
                },
                "patterns": patterns,
            }

        # ------------------------------------------------------------------ #
        # IMAGE pattern discovery (default) — split by CPL                    #
        # ------------------------------------------------------------------ #
        result = db.execute(text("""
            WITH image_performance AS (
                SELECT
                    c.image_hash,
                    c.account_id,
                    AVG(i.cpl) as avg_cpl,
                    AVG(i.ctr) as avg_ctr,
                    SUM(i.spend) as total_spend,
                    SUM(i.leads) as total_leads,
                    COUNT(DISTINCT a.ad_id) as ad_count
                FROM meta_ads_insights i
                JOIN meta_ads_ads a ON i.ad_id = a.ad_id
                JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                WHERE c.account_id = :account_id
                AND c.organization_id = :org_id
                AND c.image_hash IS NOT NULL
                AND i.date >= CURRENT_DATE - INTERVAL :days DAY
                GROUP BY c.image_hash, c.account_id
                HAVING SUM(i.spend) >= :min_spend
            )
            SELECT * FROM image_performance
            ORDER BY avg_cpl ASC
        """), {"account_id": account_id, "org_id": ctx.org_id, "days": f"{days} days", "min_spend": min_spend})

        all_images = result.fetchall()

        if len(all_images) < 4:
            return {
                "status": "insufficient_data",
                "message": f"Need at least 4 images with spend >= ${min_spend}. Found {len(all_images)}.",
                "account_id": account_id
            }

        # Split into top and bottom performers
        split_point = len(all_images) // 2
        top_performers = all_images[:split_point]
        bottom_performers = all_images[split_point:]

        # Get presigned URLs for analysis
        top_urls = []
        for img in top_performers[:5]:
            for ext in ['jpg', 'png', 'gif']:
                url = get_image_url(account_id, img.image_hash, ext)
                if url:
                    top_urls.append(url)
                    break

        bottom_urls = []
        for img in bottom_performers[-5:]:
            for ext in ['jpg', 'png', 'gif']:
                url = get_image_url(account_id, img.image_hash, ext)
                if url:
                    bottom_urls.append(url)
                    break

        if len(top_urls) < 2 or len(bottom_urls) < 2:
            return {
                "status": "insufficient_images",
                "message": "Could not find enough images in S3 for analysis",
                "top_found": len(top_urls),
                "bottom_found": len(bottom_urls)
            }

        # Analyze and compare
        comparison = await analyze_and_compare_images(top_urls, bottom_urls)

        # Store patterns in database
        patterns = comparison.get("comparison", {})
        if patterns and not patterns.get("error"):
            for pattern in patterns.get("key_differences", []):
                db.execute(text("""
                    INSERT INTO ml_visual_patterns (
                        organization_id, account_id, pattern_type, pattern_name,
                        insight_text, recommendation,
                        sample_size, confidence_score,
                        created_at, updated_at
                    ) VALUES (
                        :org_id, :account_id, 'visual_difference', :pattern_name,
                        :insight, :recommendation,
                        :sample_size, 0.8,
                        NOW(), NOW()
                    )
                    ON CONFLICT (account_id, pattern_type, pattern_name) DO UPDATE SET
                        insight_text = EXCLUDED.insight_text,
                        recommendation = EXCLUDED.recommendation,
                        sample_size = EXCLUDED.sample_size,
                        updated_at = NOW()
                """), {
                    "org_id": ctx.org_id,
                    "account_id": account_id,
                    "pattern_name": pattern.get("feature", "unknown")[:100],
                    "insight": f"Top: {pattern.get('top_performers', '')} vs Bottom: {pattern.get('bottom_performers', '')}",
                    "recommendation": pattern.get("recommendation", ""),
                    "sample_size": len(all_images)
                })
            db.commit()

        return {
            "status": "success",
            "account_id": account_id,
            "analysis_period_days": days,
            "images_analyzed": {
                "total": len(all_images),
                "top_performers": len(top_performers),
                "bottom_performers": len(bottom_performers),
                "top_avg_cpl": sum(i.avg_cpl for i in top_performers) / len(top_performers) if top_performers else 0,
                "bottom_avg_cpl": sum(i.avg_cpl for i in bottom_performers) / len(bottom_performers) if bottom_performers else 0
            },
            "patterns": patterns
        }

    except Exception as e:
        logger.error(f"Error discovering patterns for {account_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-account/{account_id}")
async def analyze_account_images(
    request: Request,
    account_id: str,
    background_tasks: BackgroundTasks,
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_GENERATION))
):
    """
    Analyze all images and videos for an account (runs in background).

    Queues Claude Vision analysis for unanalyzed images (ml_image_features)
    and unanalyzed video thumbnails (ml_video_features).
    """
    # Images not yet analyzed
    result = db.execute(text("""
        SELECT DISTINCT i.image_hash
        FROM meta_ads_images i
        WHERE i.account_id = :account_id
        AND i.organization_id = :org_id
        AND NOT EXISTS (
            SELECT 1 FROM ml_image_features f
            WHERE f.account_id = i.account_id AND f.image_hash = i.image_hash
            AND f.organization_id = :org_id
        )
        LIMIT :limit
    """), {"account_id": account_id, "org_id": ctx.org_id, "limit": limit})
    pending_images = [row.image_hash for row in result.fetchall()]

    # Videos not yet analyzed
    vid_result = db.execute(text("""
        SELECT DISTINCT v.video_id
        FROM meta_ads_videos v
        WHERE v.account_id = :account_id
        AND v.organization_id = :org_id
        AND v.download_status = 'success'
        AND NOT EXISTS (
            SELECT 1 FROM ml_video_features f
            WHERE f.account_id = v.account_id AND f.video_id = v.video_id
            AND f.organization_id = :org_id
        )
        LIMIT :limit
    """), {"account_id": account_id, "org_id": ctx.org_id, "limit": limit})
    pending_videos = [row.video_id for row in vid_result.fetchall()]

    if not pending_images and not pending_videos:
        return {
            "status": "complete",
            "message": "All images and videos already analyzed",
            "account_id": account_id,
        }

    # Capture org_id before the request scope closes
    org_id = ctx.org_id

    # Queue background task
    async def analyze_batch():
        bg_db = SessionLocal()
        try:
            activate_rls(bg_db, org_id)

            for image_hash in pending_images:
                try:
                    image_url = None
                    for ext in ['jpg', 'png', 'gif']:
                        url = get_image_url(account_id, image_hash, ext)
                        if url:
                            image_url = url
                            break
                    if not image_url:
                        continue

                    result = await analyze_image_from_url(image_url)
                    if not result.get("success"):
                        continue

                    features = flatten_analysis_to_features(result)

                    perf = bg_db.execute(text("""
                        SELECT
                            AVG(i.cpl) as avg_cpl,
                            AVG(i.ctr) as avg_ctr,
                            SUM(i.spend) as total_spend,
                            SUM(i.impressions) as total_impressions,
                            SUM(i.clicks) as total_clicks,
                            SUM(i.leads) as total_leads,
                            COUNT(DISTINCT a.ad_id) as ads_using_image
                        FROM meta_ads_insights i
                        JOIN meta_ads_ads a ON i.ad_id = a.ad_id
                        JOIN meta_ads_creatives c ON a.creative_id = c.creative_id
                        WHERE c.image_hash = :image_hash
                        AND c.account_id = :account_id
                        AND c.organization_id = :org_id
                    """), {"image_hash": image_hash, "account_id": account_id, "org_id": org_id}).fetchone()

                    if perf:
                        features["avg_cpl"] = float(perf.avg_cpl) if perf.avg_cpl else None
                        features["avg_ctr"] = float(perf.avg_ctr) if perf.avg_ctr else None
                        features["total_spend"] = float(perf.total_spend) if perf.total_spend else None
                        features["total_impressions"] = int(perf.total_impressions) if perf.total_impressions else None
                        features["total_clicks"] = int(perf.total_clicks) if perf.total_clicks else None
                        features["total_leads"] = int(perf.total_leads) if perf.total_leads else None
                        features["ads_using_image"] = int(perf.ads_using_image) if perf.ads_using_image else None

                    bg_db.execute(text("""
                        INSERT INTO ml_image_features (
                            organization_id, account_id, image_hash,
                            dominant_colors, color_temperature, contrast_level, brightness,
                            has_people, people_count, has_faces, face_count, emotions, demographics,
                            has_text_overlay, text_amount, text_readability, text_content,
                            main_subject, objects_detected, scene_type,
                            image_style, image_quality, mood, visual_complexity,
                            layout_type, focal_point, whitespace_amount,
                            has_logo, logo_position, brand_colors_present,
                            raw_analysis, analysis_model, analysis_confidence,
                            avg_cpl, avg_ctr, total_spend, total_impressions, total_clicks, total_leads, ads_using_image,
                            analyzed_at, updated_at
                        ) VALUES (
                            :org_id, :account_id, :image_hash,
                            :dominant_colors, :color_temperature, :contrast_level, :brightness,
                            :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                            :has_text_overlay, :text_amount, :text_readability, :text_content,
                            :main_subject, :objects_detected, :scene_type,
                            :image_style, :image_quality, :mood, :visual_complexity,
                            :layout_type, :focal_point, :whitespace_amount,
                            :has_logo, :logo_position, :brand_colors_present,
                            :raw_analysis, :analysis_model, :analysis_confidence,
                            :avg_cpl, :avg_ctr, :total_spend, :total_impressions, :total_clicks, :total_leads, :ads_using_image,
                            NOW(), NOW()
                        )
                        ON CONFLICT (account_id, image_hash) DO UPDATE SET
                            dominant_colors = EXCLUDED.dominant_colors,
                            color_temperature = EXCLUDED.color_temperature,
                            contrast_level = EXCLUDED.contrast_level,
                            brightness = EXCLUDED.brightness,
                            has_people = EXCLUDED.has_people,
                            people_count = EXCLUDED.people_count,
                            has_faces = EXCLUDED.has_faces,
                            face_count = EXCLUDED.face_count,
                            emotions = EXCLUDED.emotions,
                            demographics = EXCLUDED.demographics,
                            has_text_overlay = EXCLUDED.has_text_overlay,
                            text_amount = EXCLUDED.text_amount,
                            text_readability = EXCLUDED.text_readability,
                            text_content = EXCLUDED.text_content,
                            main_subject = EXCLUDED.main_subject,
                            objects_detected = EXCLUDED.objects_detected,
                            scene_type = EXCLUDED.scene_type,
                            image_style = EXCLUDED.image_style,
                            image_quality = EXCLUDED.image_quality,
                            mood = EXCLUDED.mood,
                            visual_complexity = EXCLUDED.visual_complexity,
                            layout_type = EXCLUDED.layout_type,
                            focal_point = EXCLUDED.focal_point,
                            whitespace_amount = EXCLUDED.whitespace_amount,
                            has_logo = EXCLUDED.has_logo,
                            logo_position = EXCLUDED.logo_position,
                            brand_colors_present = EXCLUDED.brand_colors_present,
                            raw_analysis = EXCLUDED.raw_analysis,
                            analysis_model = EXCLUDED.analysis_model,
                            avg_cpl = EXCLUDED.avg_cpl,
                            avg_ctr = EXCLUDED.avg_ctr,
                            total_spend = EXCLUDED.total_spend,
                            total_impressions = EXCLUDED.total_impressions,
                            total_clicks = EXCLUDED.total_clicks,
                            total_leads = EXCLUDED.total_leads,
                            ads_using_image = EXCLUDED.ads_using_image,
                            analyzed_at = NOW(),
                            updated_at = NOW()
                    """), {"org_id": org_id, "account_id": account_id, "image_hash": image_hash, **features})
                    bg_db.commit()
                    logger.info(f"Analyzed and saved image {image_hash}")
                except Exception as e:
                    logger.error(f"Error analyzing image {image_hash}: {e}")
                    bg_db.rollback()

            for video_id in pending_videos:
                try:
                    thumb_url = get_thumbnail_url_cached(account_id, video_id)
                    if not thumb_url:
                        continue

                    # Aggregate engagement metrics from daily insights (last 90 days)
                    eng_rows = bg_db.execute(text("""
                        SELECT
                            d.impressions, d.spend, d.clicks, d.actions,
                            d.video_p25_watched, d.video_p50_watched,
                            d.video_p100_watched, d.video_thruplay,
                            d.video_avg_time_watched
                        FROM meta_ads_insights_daily d
                        WHERE d.ad_id IN (
                            SELECT a.ad_id FROM meta_ads_ads a
                            WHERE a.video_id = :video_id AND a.account_id = :account_id
                            AND a.organization_id = :org_id
                        )
                        AND d.organization_id = :org_id
                        AND d.date >= NOW() - INTERVAL '90 days'
                    """), {"video_id": video_id, "account_id": account_id, "org_id": org_id}).fetchall()

                    total_impressions = 0
                    total_spend = 0.0
                    total_clicks = 0
                    total_leads = 0
                    total_p25 = 0.0
                    total_p50 = 0.0
                    total_p100 = 0.0
                    total_thruplay = 0.0
                    total_avg_watch_sum = 0.0
                    row_count = 0

                    for row in eng_rows:
                        total_impressions += int(row.impressions or 0)
                        total_spend += float(row.spend or 0)
                        total_clicks += int(row.clicks or 0)
                        total_leads += extract_leads_from_actions(row.actions)
                        total_p25 += extract_video_metric_value(row.video_p25_watched)
                        total_p50 += extract_video_metric_value(row.video_p50_watched)
                        total_p100 += extract_video_metric_value(row.video_p100_watched)
                        total_thruplay += extract_video_metric_value(row.video_thruplay)
                        total_avg_watch_sum += extract_video_metric_value(row.video_avg_time_watched)
                        row_count += 1

                    ads_count = bg_db.execute(text("""
                        SELECT COUNT(DISTINCT a.ad_id) AS cnt
                        FROM meta_ads_ads a
                        WHERE a.video_id = :video_id AND a.account_id = :account_id
                        AND a.organization_id = :org_id
                    """), {"video_id": video_id, "account_id": account_id, "org_id": org_id}).fetchone()
                    ads_using_video = int(ads_count.cnt or 0) if ads_count else 0

                    video_engagement = {
                        "hook_rate": total_p25 / total_impressions if total_impressions > 0 else 0.0,
                        "midpoint_rate": total_p50 / total_impressions if total_impressions > 0 else 0.0,
                        "completion_rate": total_p100 / total_impressions if total_impressions > 0 else 0.0,
                        "thruplay_rate": total_thruplay / total_impressions if total_impressions > 0 else 0.0,
                        "avg_watch_seconds": total_avg_watch_sum / row_count if row_count > 0 else 0.0,
                        "total_impressions": total_impressions,
                    }

                    result = await analyze_video_creative(thumb_url, video_engagement)
                    if not result.get("success"):
                        continue

                    features = flatten_video_analysis_to_features(result, video_engagement)
                    features["total_spend"] = total_spend
                    features["total_impressions"] = total_impressions
                    features["total_clicks"] = total_clicks
                    features["total_leads"] = total_leads
                    features["ads_using_video"] = ads_using_video
                    features["avg_ctr"] = total_clicks / total_impressions * 100 if total_impressions > 0 else None
                    features["avg_cpl"] = total_spend / total_leads if total_leads > 0 else None

                    bg_db.execute(text("""
                        INSERT INTO ml_video_features (
                            organization_id, account_id, video_id,
                            dominant_colors, color_temperature, contrast_level, brightness,
                            has_people, people_count, has_faces, face_count, emotions, demographics,
                            has_text_overlay, text_amount, text_readability, text_content,
                            main_subject, objects_detected, scene_type,
                            thumbnail_style, thumbnail_quality, mood, visual_complexity,
                            layout_type, focal_point, whitespace_amount,
                            has_logo, logo_position, brand_colors_present,
                            hook_rate, midpoint_rate, completion_rate, thruplay_rate, avg_watch_seconds,
                            raw_analysis, analysis_model, analysis_confidence,
                            total_spend, total_impressions, total_clicks, total_leads, avg_cpl, avg_ctr, ads_using_video,
                            analyzed_at, updated_at
                        ) VALUES (
                            :org_id, :account_id, :video_id,
                            :dominant_colors, :color_temperature, :contrast_level, :brightness,
                            :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                            :has_text_overlay, :text_amount, :text_readability, :text_content,
                            :main_subject, :objects_detected, :scene_type,
                            :thumbnail_style, :thumbnail_quality, :mood, :visual_complexity,
                            :layout_type, :focal_point, :whitespace_amount,
                            :has_logo, :logo_position, :brand_colors_present,
                            :hook_rate, :midpoint_rate, :completion_rate, :thruplay_rate, :avg_watch_seconds,
                            :raw_analysis, :analysis_model, :analysis_confidence,
                            :total_spend, :total_impressions, :total_clicks, :total_leads, :avg_cpl, :avg_ctr, :ads_using_video,
                            NOW(), NOW()
                        )
                        ON CONFLICT (account_id, video_id) DO UPDATE SET
                            dominant_colors = EXCLUDED.dominant_colors,
                            color_temperature = EXCLUDED.color_temperature,
                            contrast_level = EXCLUDED.contrast_level,
                            brightness = EXCLUDED.brightness,
                            has_people = EXCLUDED.has_people,
                            people_count = EXCLUDED.people_count,
                            has_faces = EXCLUDED.has_faces,
                            face_count = EXCLUDED.face_count,
                            emotions = EXCLUDED.emotions,
                            demographics = EXCLUDED.demographics,
                            has_text_overlay = EXCLUDED.has_text_overlay,
                            text_amount = EXCLUDED.text_amount,
                            text_readability = EXCLUDED.text_readability,
                            text_content = EXCLUDED.text_content,
                            main_subject = EXCLUDED.main_subject,
                            objects_detected = EXCLUDED.objects_detected,
                            scene_type = EXCLUDED.scene_type,
                            thumbnail_style = EXCLUDED.thumbnail_style,
                            thumbnail_quality = EXCLUDED.thumbnail_quality,
                            mood = EXCLUDED.mood,
                            visual_complexity = EXCLUDED.visual_complexity,
                            layout_type = EXCLUDED.layout_type,
                            focal_point = EXCLUDED.focal_point,
                            whitespace_amount = EXCLUDED.whitespace_amount,
                            has_logo = EXCLUDED.has_logo,
                            logo_position = EXCLUDED.logo_position,
                            brand_colors_present = EXCLUDED.brand_colors_present,
                            hook_rate = EXCLUDED.hook_rate,
                            midpoint_rate = EXCLUDED.midpoint_rate,
                            completion_rate = EXCLUDED.completion_rate,
                            thruplay_rate = EXCLUDED.thruplay_rate,
                            avg_watch_seconds = EXCLUDED.avg_watch_seconds,
                            raw_analysis = EXCLUDED.raw_analysis,
                            analysis_model = EXCLUDED.analysis_model,
                            total_spend = EXCLUDED.total_spend,
                            total_impressions = EXCLUDED.total_impressions,
                            total_clicks = EXCLUDED.total_clicks,
                            total_leads = EXCLUDED.total_leads,
                            avg_cpl = EXCLUDED.avg_cpl,
                            avg_ctr = EXCLUDED.avg_ctr,
                            ads_using_video = EXCLUDED.ads_using_video,
                            analyzed_at = NOW(),
                            updated_at = NOW()
                    """), {"org_id": org_id, "account_id": account_id, "video_id": video_id, **features})
                    bg_db.commit()
                    logger.info(f"Analyzed and saved video thumbnail {video_id}")
                except Exception as e:
                    logger.error(f"Error analyzing video {video_id}: {e}")
                    bg_db.rollback()
        finally:
            bg_db.close()

    background_tasks.add_task(analyze_batch)

    return {
        "status": "queued",
        "message": f"Analysis started for {len(pending_images)} images and {len(pending_videos)} videos",
        "account_id": account_id,
        "images_to_analyze": len(pending_images),
        "videos_to_analyze": len(pending_videos),
    }


@router.get("/insights/{account_id}")
async def get_visual_insights(
    request: Request,
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS))
):
    """
    Get aggregated visual insights for an account based on analyzed images.
    """
    try:
        # Get feature correlations with performance
        result = db.execute(text("""
            SELECT
                mood,
                has_faces,
                has_text_overlay,
                text_amount,
                image_style,
                COUNT(*) as image_count,
                AVG(avg_cpl) as avg_cpl,
                AVG(avg_ctr) as avg_ctr,
                SUM(total_leads) as total_leads
            FROM ml_image_features
            WHERE account_id = :account_id
            AND organization_id = :org_id
            AND avg_cpl IS NOT NULL
            GROUP BY mood, has_faces, has_text_overlay, text_amount, image_style
            HAVING COUNT(*) >= 2
            ORDER BY avg_cpl ASC
        """), {"account_id": account_id, "org_id": ctx.org_id})

        feature_performance = result.fetchall()

        # Get stored patterns
        patterns_result = db.execute(text("""
            SELECT * FROM ml_visual_patterns
            WHERE account_id = :account_id
            AND organization_id = :org_id
            ORDER BY updated_at DESC
            LIMIT 20
        """), {"account_id": account_id, "org_id": ctx.org_id})

        patterns = patterns_result.fetchall()

        # Video engagement insights from ml_video_features
        video_result = db.execute(text("""
            SELECT
                mood,
                has_faces,
                has_text_overlay,
                thumbnail_style,
                COUNT(*) as video_count,
                AVG(hook_rate) as avg_hook_rate,
                AVG(midpoint_rate) as avg_midpoint_rate,
                AVG(completion_rate) as avg_completion_rate,
                AVG(thruplay_rate) as avg_thruplay_rate,
                AVG(avg_watch_seconds) as avg_watch_seconds,
                AVG(avg_cpl) as avg_cpl,
                SUM(total_leads) as total_leads
            FROM ml_video_features
            WHERE account_id = :account_id
            AND organization_id = :org_id
            AND hook_rate IS NOT NULL
            GROUP BY mood, has_faces, has_text_overlay, thumbnail_style
            HAVING COUNT(*) >= 1
            ORDER BY avg_thruplay_rate DESC NULLS LAST
        """), {"account_id": account_id, "org_id": ctx.org_id})

        video_feature_rows = video_result.fetchall()

        # Aggregate insights
        mood_performance = {}
        face_performance = {"with_faces": [], "without_faces": []}
        text_performance = {}
        style_performance = {}

        for row in feature_performance:
            if row.mood:
                if row.mood not in mood_performance:
                    mood_performance[row.mood] = []
                mood_performance[row.mood].append(row.avg_cpl)

            if row.has_faces:
                face_performance["with_faces"].append(row.avg_cpl)
            else:
                face_performance["without_faces"].append(row.avg_cpl)

            if row.text_amount:
                if row.text_amount not in text_performance:
                    text_performance[row.text_amount] = []
                text_performance[row.text_amount].append(row.avg_cpl)

            if row.image_style:
                if row.image_style not in style_performance:
                    style_performance[row.image_style] = []
                style_performance[row.image_style].append(row.avg_cpl)

        # Aggregate video engagement by mood and face presence
        video_mood_engagement = {}
        video_face_engagement = {"with_faces": [], "without_faces": []}
        video_text_engagement = {}

        for row in video_feature_rows:
            thruplay = float(row.avg_thruplay_rate) if row.avg_thruplay_rate else 0.0
            hook = float(row.avg_hook_rate) if row.avg_hook_rate else 0.0
            completion = float(row.avg_completion_rate) if row.avg_completion_rate else 0.0

            if row.mood:
                if row.mood not in video_mood_engagement:
                    video_mood_engagement[row.mood] = []
                video_mood_engagement[row.mood].append({"thruplay": thruplay, "hook": hook, "completion": completion})

            if row.has_faces:
                video_face_engagement["with_faces"].append(thruplay)
            else:
                video_face_engagement["without_faces"].append(thruplay)

            if row.has_text_overlay is not None:
                key = "with_text" if row.has_text_overlay else "no_text"
                if key not in video_text_engagement:
                    video_text_engagement[key] = []
                video_text_engagement[key].append(thruplay)

        # Calculate averages
        def avg(lst):
            return sum(lst) / len(lst) if lst else None

        def avg_dict_key(lst, key):
            vals = [x[key] for x in lst if x.get(key) is not None]
            return sum(vals) / len(vals) if vals else None

        return {
            "account_id": account_id,
            "images_analyzed": len(feature_performance),
            "videos_analyzed": len(video_feature_rows),
            "insights": {
                "mood_impact": {
                    mood: {"avg_cpl": avg(cpls), "count": len(cpls)}
                    for mood, cpls in mood_performance.items()
                },
                "face_impact": {
                    "with_faces": {"avg_cpl": avg(face_performance["with_faces"]), "count": len(face_performance["with_faces"])},
                    "without_faces": {"avg_cpl": avg(face_performance["without_faces"]), "count": len(face_performance["without_faces"])}
                },
                "text_impact": {
                    text: {"avg_cpl": avg(cpls), "count": len(cpls)}
                    for text, cpls in text_performance.items()
                },
                "style_impact": {
                    style: {"avg_cpl": avg(cpls), "count": len(cpls)}
                    for style, cpls in style_performance.items()
                }
            },
            "video_insights": {
                "mood_engagement": {
                    mood: {
                        "avg_thruplay_rate": avg_dict_key(rows, "thruplay"),
                        "avg_hook_rate": avg_dict_key(rows, "hook"),
                        "avg_completion_rate": avg_dict_key(rows, "completion"),
                        "count": len(rows),
                    }
                    for mood, rows in video_mood_engagement.items()
                },
                "face_engagement": {
                    "with_faces": {"avg_thruplay_rate": avg(video_face_engagement["with_faces"]), "count": len(video_face_engagement["with_faces"])},
                    "without_faces": {"avg_thruplay_rate": avg(video_face_engagement["without_faces"]), "count": len(video_face_engagement["without_faces"])},
                },
                "text_overlay_engagement": {
                    key: {"avg_thruplay_rate": avg(vals), "count": len(vals)}
                    for key, vals in video_text_engagement.items()
                },
            },
            "patterns": [
                {
                    "type": p.pattern_type,
                    "name": p.pattern_name,
                    "insight": p.insight_text,
                    "recommendation": p.recommendation,
                    "confidence": p.confidence_score
                }
                for p in patterns
            ]
        }

    except Exception as e:
        logger.error(f"Error getting insights for {account_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
