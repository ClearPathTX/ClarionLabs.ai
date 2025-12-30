"""
Recommendation Linkage Tasks

Links implemented recommendations to actual Google Ads changes.
This bridges the gap between recommendation_feedback and google_ads_change_events tables.

Purpose: Enable the ML learning loop to understand which recommendations led to which changes.
"""

import json
import os
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_marketing_db, get_app_db
from app.models.sqlalchemy_models import (
    # RecommendationFeedback,  # TODO: Model not found - needs to be created
    ChangeEvent,
    GoogleAdsChangeEvent
)


def find_matching_changes(
    marketing_db: Session,
    app_db: Session,
    campaign_id: int,
    recommendation_type: str,
    implementation_date: datetime,
    customer_id: str = None,
    time_window_days: int = 2
) -> list:
    """
    Find Google Ads changes that likely correspond to a recommendation.

    Args:
        marketing_db: Marketing database session
        app_db: Application database session
        campaign_id: Campaign ID from recommendation
        recommendation_type: Type of recommendation (bid_adjustment, keyword_pause, etc.)
        implementation_date: When the recommendation was marked as implemented
        customer_id: Customer ID (optional, for additional filtering)
        time_window_days: Days after implementation to search (default 2)

    Returns:
        List of matching ChangeEvent objects with match_confidence scores
    """
    try:
        # Define matching windows
        min_date = (implementation_date - timedelta(days=1)).strftime('%Y-%m-%d')
        max_date = (implementation_date + timedelta(days=time_window_days)).strftime('%Y-%m-%d')

        # Map recommendation types to expected change types
        resource_type_map = {
            'bid_adjustment': ['CAMPAIGN_CRITERION', 'AD_GROUP_CRITERION'],
            'keyword_pause': ['AD_GROUP_CRITERION'],
            'keyword_add': ['AD_GROUP_CRITERION'],
            'budget_shift': ['CAMPAIGN_BUDGET'],
            'budget_increase': ['CAMPAIGN_BUDGET'],
            'budget_decrease': ['CAMPAIGN_BUDGET'],
            'campaign_pause': ['CAMPAIGN'],
            'campaign_enable': ['CAMPAIGN'],
            'ad_group_pause': ['AD_GROUP'],
            'ad_group_enable': ['AD_GROUP'],
            'ad_copy_change': ['AD', 'AD_GROUP_AD'],
        }

        expected_resource_types = resource_type_map.get(recommendation_type, [])

        # Query for changes matching the campaign, type, and time window
        query = """
            SELECT
                ce.id,
                ce.change_date_time,
                ce.change_resource_type,
                ce.resource_change_operation,
                ce.campaign_id,
                ce.campaign_name,
                ce.changed_fields,
                ce.old_resource_json,
                ce.new_resource_json,
                cp.impressions_before,
                cp.impressions_after,
                cp.clicks_before,
                cp.clicks_after,
                cp.cost_before,
                cp.cost_after,
                cp.conversions_before,
                cp.conversions_after
            FROM google_ads_change_events ce
            LEFT JOIN (
                SELECT
                    customer_id,
                    SUM(CASE WHEN date >= :before_start AND date <= :before_end THEN impressions ELSE 0 END) as impressions_before,
                    SUM(CASE WHEN date >= :after_start AND date <= :after_end THEN impressions ELSE 0 END) as impressions_after,
                    SUM(CASE WHEN date >= :before_start AND date <= :before_end THEN clicks ELSE 0 END) as clicks_before,
                    SUM(CASE WHEN date >= :after_start AND date <= :after_end THEN clicks ELSE 0 END) as clicks_after,
                    SUM(CASE WHEN date >= :before_start AND date <= :before_end THEN cost_micros / 1000000.0 ELSE 0 END) as cost_before,
                    SUM(CASE WHEN date >= :after_start AND date <= :after_end THEN cost_micros / 1000000.0 ELSE 0 END) as cost_after,
                    SUM(CASE WHEN date >= :before_start AND date <= :before_end THEN conversions ELSE 0 END) as conversions_before,
                    SUM(CASE WHEN date >= :after_start AND date <= :after_end THEN conversions ELSE 0 END) as conversions_after
                FROM campaign_performance
                WHERE customer_id = :customer_id
                GROUP BY customer_id
            ) cp ON ce.customer_id::text = cp.customer_id::text
            WHERE ce.campaign_id = :campaign_id
            AND ce.change_date_time::date BETWEEN :min_date AND :max_date
            AND ce.change_resource_type = ANY(:resource_types)
        """

        params = {
            'campaign_id': campaign_id,
            'min_date': min_date,
            'max_date': max_date,
            'customer_id': customer_id,
            'resource_types': expected_resource_types,
            'before_start': (implementation_date - timedelta(days=7)).strftime('%Y-%m-%d'),
            'before_end': (implementation_date - timedelta(days=1)).strftime('%Y-%m-%d'),
            'after_start': (implementation_date + timedelta(days=1)).strftime('%Y-%m-%d'),
            'after_end': (implementation_date + timedelta(days=7)).strftime('%Y-%m-%d'),
        }

        result = marketing_db.execute(text(query), params)
        rows = result.fetchall()

        matches = []
        for row in rows:
            match = {
                'id': row[0],
                'change_date_time': row[1],
                'change_resource_type': row[2],
                'resource_change_operation': row[3],
                'campaign_id': row[4],
                'campaign_name': row[5],
                'changed_fields': row[6],
                'old_resource_json': row[7],
                'new_resource_json': row[8],
                'impressions_before': row[9],
                'impressions_after': row[10],
                'clicks_before': row[11],
                'clicks_after': row[12],
                'cost_before': row[13],
                'cost_after': row[14],
                'conversions_before': row[15],
                'conversions_after': row[16],
            }

            # Calculate match confidence
            match['match_confidence'] = calculate_match_confidence(
                recommendation_type,
                row[3],  # resource_change_operation
                row[6],  # changed_fields
                row[1],  # change_date_time
                implementation_date
            )

            matches.append(match)

        return sorted(matches, key=lambda x: x['match_confidence'], reverse=True)

    except Exception as e:
        logger.error(f"Error finding matching changes: {e}")
        return []


def calculate_match_confidence(
    recommendation_type: str,
    operation: str,
    changed_fields: str,
    change_date: datetime,
    implementation_date: datetime
) -> int:
    """
    Calculate how confident we are that this change matches the recommendation.
    Returns a score 0-100.
    """
    confidence = 50  # Base confidence

    # Perfect timing match (+25)
    time_diff = abs((change_date - implementation_date).total_seconds() / 3600)
    if time_diff < 2:  # Within 2 hours
        confidence += 25
    elif time_diff < 24:  # Within 1 day
        confidence += 15
    elif time_diff < 48:  # Within 2 days
        confidence += 5

    # Operation matching
    expected_operations = {
        'bid_adjustment': ['UPDATE'],
        'keyword_pause': ['REMOVE'],
        'keyword_add': ['CREATE'],
        'budget_shift': ['UPDATE'],
        'campaign_pause': ['REMOVE'],
        'campaign_enable': ['CREATE'],
        'ad_group_pause': ['REMOVE'],
        'ad_group_enable': ['CREATE'],
    }

    if recommendation_type in expected_operations:
        if operation in expected_operations[recommendation_type]:
            confidence += 20

    # Cap at 100
    return min(confidence, 100)


def link_recommendations_to_changes():
    """
    Celery task: Link implemented recommendations to actual Google Ads changes.
    Runs daily to process recommendations marked as 'implemented' in the last 7 days.

    Populates:
    - google_ads_change_events.recommendation_feedback_id (FK)
    - google_ads_change_events.match_confidence (0-100)
    - google_ads_change_events.match_method ('automatic_perfect', 'automatic_ambiguous', 'needs_review')
    - google_ads_change_events.user_confirmed (boolean, initially False)
    """
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        # Create database connections
        marketing_url = (
            f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
            f"@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
        )
        app_url = (
            f"postgresql://{os.getenv('APP_DB_USER')}:{os.getenv('APP_DB_PASSWORD')}"
            f"@{os.getenv('APP_DB_SERVER')}:{os.getenv('APP_DB_PORT')}/{os.getenv('APP_DB_NAME')}"
        )

        marketing_engine = create_engine(marketing_url)
        app_engine = create_engine(app_url)

        MarketingSession = sessionmaker(bind=marketing_engine)
        AppSession = sessionmaker(bind=app_engine)

        marketing_db = MarketingSession()
        app_db = AppSession()

        # Get unmatched implemented recommendations from last 7 days
        cutoff_date = datetime.utcnow() - timedelta(days=7)

        query = """
            SELECT id, campaign_id, recommendation_type, implementation_date, customer_id
            FROM recommendation_feedback
            WHERE feedback_status = 'implemented'
            AND implementation_date >= :cutoff_date
            AND (recommendation_feedback_id IS NULL OR recommendation_feedback_id = '')
            ORDER BY implementation_date DESC
        """

        unmatched_recs = app_db.execute(text(query), {"cutoff_date": cutoff_date}).fetchall()

        linked_count = 0
        ambiguous_count = 0
        no_match_count = 0

        for rec_row in unmatched_recs:
            rec_id, campaign_id, rec_type, impl_date, customer_id = rec_row

            # Find matching changes
            matches = find_matching_changes(
                marketing_db=marketing_db,
                app_db=app_db,
                campaign_id=campaign_id,
                recommendation_type=rec_type,
                implementation_date=impl_date,
                customer_id=customer_id
            )

            if len(matches) == 1 and matches[0]['match_confidence'] >= 80:
                # Perfect match - auto-link
                match = matches[0]

                update_query = """
                    UPDATE google_ads_change_events
                    SET recommendation_feedback_id = :rec_id,
                        match_confidence = :confidence,
                        match_method = 'automatic_perfect',
                        user_confirmed = false
                    WHERE id = :change_id
                """
                marketing_db.execute(text(update_query), {
                    "rec_id": rec_id,
                    "confidence": match['match_confidence'],
                    "change_id": match['id']
                })
                marketing_db.commit()

                logger.info(
                    f"Linked recommendation {rec_id} ({rec_type}) "
                    f"to change {match['id']} with confidence {match['match_confidence']}%"
                )
                linked_count += 1

            elif len(matches) > 1:
                # Multiple candidates - flag for user review
                match_ids = json.dumps([m['id'] for m in matches[:3]])

                update_query = """
                    UPDATE google_ads_change_events
                    SET potential_match_ids = :match_ids,
                        match_method = 'automatic_ambiguous'
                    WHERE id = :change_id
                """

                for match in matches[:3]:
                    marketing_db.execute(text(update_query), {
                        "match_ids": match_ids,
                        "change_id": match['id']
                    })
                marketing_db.commit()

                logger.info(
                    f"Recommendation {rec_id} ({rec_type}) "
                    f"has {len(matches)} potential matches, flagged for review"
                )
                ambiguous_count += 1

            elif len(matches) > 0 and matches[0]['match_confidence'] >= 60:
                # Moderate confidence match - flag for review
                match = matches[0]

                update_query = """
                    UPDATE google_ads_change_events
                    SET match_confidence = :confidence,
                        potential_match_ids = :match_ids,
                        match_method = 'needs_review'
                    WHERE id = :change_id
                """
                marketing_db.execute(text(update_query), {
                    "confidence": match['match_confidence'],
                    "match_ids": json.dumps([match['id']]),
                    "change_id": match['id']
                })
                marketing_db.commit()

                logger.info(
                    f"Recommendation {rec_id} ({rec_type}) "
                    f"has moderate confidence match {match['id']} ({match['match_confidence']}%), "
                    f"flagged for user review"
                )
                ambiguous_count += 1

            else:
                # No good match found
                no_match_count += 1
                logger.debug(
                    f"No matching changes found for recommendation {rec_id} "
                    f"({rec_type})"
                )

        logger.success(
            f"Recommendation linkage complete: {linked_count} linked, "
            f"{ambiguous_count} ambiguous, {no_match_count} no match"
        )

        return {
            'status': 'success',
            'linked': linked_count,
            'ambiguous': ambiguous_count,
            'no_match': no_match_count,
            'timestamp': datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in recommendation linkage task: {e}")
        return {
            'status': 'error',
            'error': str(e)
        }
    finally:
        if 'marketing_db' in locals():
            marketing_db.close()
        if 'app_db' in locals():
            app_db.close()


def process_user_match_confirmation(recommendation_id: int, change_id: int, marketing_db: Session) -> bool:
    """
    Process when a user confirms a match between recommendation and change.

    Args:
        recommendation_id: ID from recommendation_feedback table
        change_id: ID from google_ads_change_events table
        marketing_db: Marketing database session (where change_events lives)

    Returns:
        True if successfully linked, False otherwise
    """
    try:
        # Update google_ads_change_events with the confirmed link
        query = """
            UPDATE google_ads_change_events
            SET recommendation_feedback_id = :rec_id,
                match_method = 'user_confirmed',
                user_confirmed = true
            WHERE id = :change_id
        """
        marketing_db.execute(text(query), {
            "rec_id": recommendation_id,
            "change_id": change_id
        })
        marketing_db.commit()

        logger.info(
            f"User confirmed link between recommendation {recommendation_id} "
            f"and change {change_id}"
        )
        return True

    except Exception as e:
        logger.error(f"Error processing user match confirmation: {e}")
        return False


if __name__ == '__main__':
    # For manual testing
    result = link_recommendations_to_changes()
    print(result)
