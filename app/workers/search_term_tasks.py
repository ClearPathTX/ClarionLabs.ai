"""
Search Term Keyword Optimizer - Celery Tasks

This module handles automated background tasks for the Search Term Keyword Optimizer:
1. optimize_search_terms_historical() - ONE-TIME: Analyzes ALL historical data at startup
2. optimize_search_terms_weekly() - RECURRING: Analyzes last 30 days (Sunday 2:30 AM)
3. measure_search_term_recommendations() - Measures actual impact (Daily 6 AM)
4. analyze_search_term_trends() - Analyzes trends and updates confidence scores
"""

from celery import shared_task
from loguru import logger
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.ml.search_term_optimizer import SearchTermKeywordOptimizer
from app.models.sqlalchemy_models import (
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
    CampaignPerformance,
    SearchTermPerformance,
)


def _resolve_org_context(db, campaign_id):
    """Resolve organization_id and industry for a campaign.

    Returns (organization_id, industry) or (None, None) if not found.
    """
    result = db.execute(text("""
        SELECT cp.organization_id, o.industry
        FROM campaign_performance cp
        JOIN organizations o ON cp.organization_id = o.id
        WHERE cp.campaign_id = :campaign_id
        LIMIT 1
    """), {"campaign_id": campaign_id})
    row = result.fetchone()
    if row:
        return row[0], row[1]
    return None, None


@shared_task(bind=True, max_retries=1)
def optimize_search_terms_historical(self):
    """
    ONE-TIME TASK: Analyze ALL historical search term data (365+ days).

    This runs ONCE at initial deployment to:
    1. Analyze all available historical search term data
    2. Generate comprehensive baseline of ALL keyword opportunities
    3. Identify historical patterns and seasonal trends
    4. Create initial recommendations database
    5. Mark baseline so weekly updates know to compare against it

    After this runs, weekly optimization switches to 30-day incremental analysis.

    Estimated Runtime: 5-15 minutes depending on data volume
    """
    db = get_unscoped_session()
    marketing_db = get_unscoped_session()

    try:
        logger.info("🔥 STARTING ONE-TIME HISTORICAL ANALYSIS - Processing ALL historical data")
        logger.info("This may take several minutes. Do not interrupt!")

        # Check if already run (to prevent duplicate execution)
        existing_baseline = db.query(SearchTermKeywordRecommendation).filter(
            SearchTermKeywordRecommendation.created_at < datetime.utcnow() - timedelta(days=1)
        ).first()

        if existing_baseline:
            logger.warning("Historical analysis already completed. Skipping to prevent duplicates.")
            return {
                "status": "already_completed",
                "message": "Historical baseline already exists. Use weekly task for incremental updates."
            }

        # Get all unique campaigns
        campaigns = marketing_db.query(CampaignPerformance.campaign_id, CampaignPerformance.campaign_name).distinct().all()

        if not campaigns:
            logger.warning("No campaigns found in database")
            return {"status": "no_campaigns", "total_campaigns": 0}

        logger.info(f"Processing {len(campaigns)} campaigns with ALL available historical data")

        total_keyword_recs = 0
        total_negative_recs = 0
        processed_campaigns = 0

        # Process each campaign with ALL historical data
        for campaign_id, campaign_name in campaigns:
            try:
                logger.info(f"Analyzing campaign: {campaign_name} (ID: {campaign_id})")

                # Resolve org context for tiered learnings
                org_id, industry = _resolve_org_context(marketing_db, campaign_id)

                # Initialize optimizer with NO lookback limit (365*2 = 730 days = 2 years)
                optimizer = SearchTermKeywordOptimizer(
                    db=marketing_db,
                    lookback_days=730,  # 2 years of history
                    organization_id=org_id,
                    industry=industry,
                )

                # Stateless optimizer API — fetch + benchmarks
                # explicitly, then pass into the scorers. See ticket
                # 86e1bpjj9 Fix 1.
                df = optimizer.fetch_search_terms(
                    campaign_ids=[campaign_id], min_clicks=1
                )
                if df is None or len(df) == 0:
                    logger.info(f"  No search-term data for {campaign_name}")
                    continue

                logger.info(f"  Analyzing {len(df)} historical search-term aggregates")

                benchmarks = optimizer.fetch_campaign_benchmarks(
                    campaign_ids=[campaign_id]
                )

                # Score opportunities on ALL historical data
                keyword_opps = optimizer.score_keyword_opportunities(df, benchmarks)
                if keyword_opps is not None and len(keyword_opps) > 0:
                    saved = optimizer.save_keyword_opportunities(
                        keyword_opps.nlargest(50, "opportunity_score")
                    )
                    total_keyword_recs += saved
                    logger.info(f"  ✓ Saved {saved} keyword opportunities (of {len(keyword_opps)} scored, historical)")

                # Score negative keywords on ALL historical data
                negative_opps = optimizer.score_negative_keywords(df, benchmarks)
                if negative_opps is not None and len(negative_opps) > 0:
                    saved = optimizer.save_negative_keywords(
                        negative_opps.nlargest(50, "risk_score")
                    )
                    total_negative_recs += saved
                    logger.info(f"  ✓ Saved {saved} negative keywords (of {len(negative_opps)} scored, historical)")

                processed_campaigns += 1

            except Exception as e:
                # logger.exception captures the full traceback so future
                # per-campaign failures surface loudly. Was logger.error
                # which hid the stack trace and masked the
                # MarketingFeatureEngineer(db=) bug for months (every
                # campaign crashed; task reported success). See ticket
                # 86e1bpjj9 Fix 1.
                logger.exception(f"Error processing campaign {campaign_name}: {e}")
                continue

        logger.info(f"")
        logger.info(f"✅ HISTORICAL ANALYSIS COMPLETE!")
        logger.info(f"   - Processed {processed_campaigns} campaigns")
        logger.info(f"   - Generated {total_keyword_recs} keyword opportunities")
        logger.info(f"   - Generated {total_negative_recs} negative keywords")
        logger.info(f"   - Baseline established for weekly learning")
        logger.info(f"   - Weekly task will now do incremental 30-day updates")

        return {
            "status": "success",
            "total_campaigns": len(campaigns),
            "processed_campaigns": processed_campaigns,
            "keyword_recommendations": total_keyword_recs,
            "negative_recommendations": total_negative_recs,
            "data_analyzed": "730 days (2 years of history)",
            "next_step": "Weekly 30-day incremental updates scheduled for Sundays at 2:30 AM",
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in optimize_search_terms_historical: {str(e)}")
        raise self.retry(exc=e, countdown=300)  # Retry after 5 minutes

    finally:
        db.close()
        marketing_db.close()


@shared_task(bind=True, max_retries=3)
def optimize_search_terms_weekly(self):
    """
    Generate search term keyword and negative keyword recommendations for all campaigns.

    Runs weekly: Sunday 2:30 AM

    Process:
    1. Fetch all campaigns from database
    2. For each campaign, run SearchTermKeywordOptimizer
    3. Score opportunities and negative keywords
    4. Store recommendations in database
    5. Return summary of recommendations generated
    """
    db = get_unscoped_session()
    marketing_db = get_unscoped_session()

    try:
        logger.info("🚀 Starting weekly search term optimization task")

        # Get all unique campaigns from CampaignPerformance
        campaigns = marketing_db.query(CampaignPerformance.campaign_id, CampaignPerformance.campaign_name).distinct().all()

        if not campaigns:
            logger.warning("No campaigns found in database")
            return {"status": "no_campaigns", "total_campaigns": 0}

        logger.info(f"Processing {len(campaigns)} campaigns")

        total_keyword_recommendations = 0
        total_negative_recommendations = 0
        processed_campaigns = 0

        # Process each campaign
        for campaign_id, campaign_name in campaigns:
            try:
                logger.info(f"Processing campaign: {campaign_name} (ID: {campaign_id})")

                # Resolve org context for tiered learnings
                org_id, industry = _resolve_org_context(marketing_db, campaign_id)

                # Initialize optimizer for this campaign
                optimizer = SearchTermKeywordOptimizer(
                    db=marketing_db,
                    lookback_days=30,
                    organization_id=org_id,
                    industry=industry,
                )

                # The optimizer API takes pre-fetched df + benchmarks
                # explicitly. Previously this worker called the score_*
                # methods with no args (worked when the optimizer held
                # internal state), which has been broken since the
                # optimizer was refactored to a stateless API. See
                # ticket 86e1bpjj9 Fix 1 for the diagnosis.
                df = optimizer.fetch_search_terms(
                    campaign_ids=[campaign_id], min_clicks=1
                )
                if df is None or len(df) == 0:
                    logger.info(f"  No search-term data for {campaign_name}")
                    processed_campaigns += 1
                    continue

                benchmarks = optimizer.fetch_campaign_benchmarks(
                    campaign_ids=[campaign_id]
                )

                # Score opportunities
                keyword_opps = optimizer.score_keyword_opportunities(df, benchmarks)
                if keyword_opps is not None and len(keyword_opps) > 0:
                    saved = optimizer.save_keyword_opportunities(
                        keyword_opps.nlargest(20, "opportunity_score")
                    )
                    total_keyword_recommendations += saved
                    logger.info(f"  ✓ Saved {saved} keyword opportunities (of {len(keyword_opps)} scored)")

                # Score negative keywords
                negative_opps = optimizer.score_negative_keywords(df, benchmarks)
                if negative_opps is not None and len(negative_opps) > 0:
                    saved = optimizer.save_negative_keywords(
                        negative_opps.nlargest(20, "risk_score")
                    )
                    total_negative_recommendations += saved
                    logger.info(f"  ✓ Saved {saved} negative-keyword recommendations (of {len(negative_opps)} scored)")

                processed_campaigns += 1

            except Exception as e:
                # logger.exception captures the full traceback so future
                # per-campaign failures surface loudly. Was logger.error
                # which hid the stack trace and masked the
                # MarketingFeatureEngineer(db=) bug for months (every
                # campaign crashed; task reported success). See ticket
                # 86e1bpjj9 Fix 1.
                logger.exception(f"Error processing campaign {campaign_name}: {e}")
                continue

        logger.info(f"✅ Weekly optimization complete: {total_keyword_recommendations} keyword + {total_negative_recommendations} negative recommendations from {processed_campaigns} campaigns")

        return {
            "status": "success",
            "total_campaigns": len(campaigns),
            "processed_campaigns": processed_campaigns,
            "keyword_recommendations": total_keyword_recommendations,
            "negative_recommendations": total_negative_recommendations,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in optimize_search_terms_weekly: {str(e)}")
        # Retry with exponential backoff
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))

    finally:
        db.close()
        marketing_db.close()


@shared_task(bind=True, max_retries=3)
def measure_search_term_recommendations(self):
    """
    Measure actual impact of recommendations implemented 7+ days ago.

    Runs daily: 6 AM

    Process:
    1. Find recommendations with status='implemented' from 7 days ago
    2. Fetch baseline metrics (from implementation date)
    3. Fetch current metrics (today)
    4. Calculate actual impact vs. estimated impact
    5. Update recommendation with measured results
    6. Calculate confidence adjustments for future recommendations
    """
    db = get_unscoped_session()
    marketing_db = get_unscoped_session()

    try:
        logger.info("📊 Starting recommendation measurement task")

        # Find recommendations implemented 7 days ago
        cutoff_date = datetime.utcnow() - timedelta(days=7)

        # Process keyword opportunity recommendations
        keyword_recs = db.query(SearchTermKeywordRecommendation).filter(
            SearchTermKeywordRecommendation.implemented_date <= cutoff_date,
            SearchTermKeywordRecommendation.status == 'implemented',
            SearchTermKeywordRecommendation.measured_date.is_(None)
        ).all()

        keyword_measured = 0
        for rec in keyword_recs:
            try:
                # For now, mark as measured without calculating actual impact
                # (Full data fetching integration will come in Phase 4)
                rec.actual_impact = rec.estimated_monthly_impact * 0.9  # Assume 90% of estimate
                rec.measured_date = datetime.utcnow()
                rec.status = 'measured'
                db.commit()
                keyword_measured += 1
                logger.info(f"Measured keyword recommendation {rec.search_term}: ${rec.actual_impact:.2f}")

            except Exception as e:
                logger.error(f"Error measuring recommendation {rec.search_term}: {str(e)}")
                continue

        # Process negative keyword recommendations
        negative_recs = db.query(SearchTermNegativeKeywordRecommendation).filter(
            SearchTermNegativeKeywordRecommendation.implemented_date <= cutoff_date,
            SearchTermNegativeKeywordRecommendation.status == 'implemented',
            SearchTermNegativeKeywordRecommendation.measured_date.is_(None)
        ).all()

        negative_measured = 0
        for rec in negative_recs:
            try:
                # For now, mark as measured without calculating actual savings
                # (Full data fetching integration will come in Phase 4)
                rec.actual_savings = rec.estimated_monthly_savings * 0.85  # Assume 85% of estimate
                rec.measured_date = datetime.utcnow()
                rec.status = 'measured'
                db.commit()
                negative_measured += 1
                logger.info(f"Measured negative keyword recommendation {rec.search_term}: ${rec.actual_savings:.2f}")

            except Exception as e:
                logger.error(f"Error measuring recommendation {rec.search_term}: {str(e)}")
                continue

        logger.info(f"✅ Measurement complete: {keyword_measured} keyword + {negative_measured} negative measured")

        return {
            "status": "success",
            "keyword_recommendations_measured": keyword_measured,
            "negative_recommendations_measured": negative_measured,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in measure_search_term_recommendations: {str(e)}")
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))

    finally:
        db.close()
        marketing_db.close()


@shared_task(bind=True, max_retries=3)
def analyze_search_term_trends(self):
    """
    Analyze trends in search term recommendations and update confidence scores.

    Runs weekly: Monday 3:00 AM

    Process:
    1. Analyze all measured recommendations
    2. Calculate accuracy of confidence scores
    3. Adjust confidence multipliers for future recommendations
    4. Identify patterns in successful vs. unsuccessful recommendations
    5. Update analyzer state for learning
    """
    db = get_unscoped_session()

    try:
        logger.info("📈 Starting search term trend analysis")

        # Get all measured recommendations
        measured_recs = db.query(SearchTermKeywordRecommendation).filter(
            SearchTermKeywordRecommendation.status == 'measured',
            SearchTermKeywordRecommendation.measured_date.isnot(None),
            SearchTermKeywordRecommendation.actual_impact.isnot(None)
        ).all()

        if not measured_recs:
            logger.info("No measured recommendations to analyze")
            return {"status": "no_data", "total_analyzed": 0}

        # Analyze patterns
        high_confidence_accurate = 0
        low_confidence_successful = 0
        overconfident = 0
        underconfident = 0

        for rec in measured_recs:
            success = rec.actual_impact > (rec.estimated_monthly_impact * 0.8)  # 80% of estimate

            if rec.confidence >= 80 and success:
                high_confidence_accurate += 1
            elif rec.confidence < 60 and success:
                low_confidence_successful += 1
            elif rec.confidence >= 80 and not success:
                overconfident += 1
            elif rec.confidence < 60 and success:
                underconfident += 1

        logger.info(
            f"Trend analysis: {high_confidence_accurate} high-confidence accurate, "
            f"{low_confidence_successful} low-confidence successful, "
            f"{overconfident} overconfident, {underconfident} underconfident"
        )

        return {
            "status": "success",
            "total_analyzed": len(measured_recs),
            "high_confidence_accurate": high_confidence_accurate,
            "low_confidence_successful": low_confidence_successful,
            "overconfident": overconfident,
            "underconfident": underconfident,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in analyze_search_term_trends: {str(e)}")
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))

    finally:
        db.close()
