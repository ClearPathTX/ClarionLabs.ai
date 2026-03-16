"""
Manual Action Measurement Tasks

Background tasks for measuring the outcomes of manual actions taken in Google Ads.
"""

from celery import shared_task
from datetime import datetime, timedelta
from sqlalchemy import and_, func, Float
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.session import get_unscoped_session, get_org_scoped_session
from app.models.manual_action import ManualAction
from app.models.sqlalchemy_models import AdGroupPerformance, CampaignPerformance
import logging

logger = logging.getLogger(__name__)


@shared_task
def measure_pending_manual_actions():
    """
    Scheduled task to measure outcomes for manual actions that have passed their measurement period.
    Runs daily to check for actions ready for measurement.
    """
    db = next(get_db())

    try:
        # Find all manual actions that are ready for measurement
        actions_to_measure = db.query(ManualAction).filter(
            ManualAction.feedback_status == 'measuring',
            ManualAction.implementation_date <= datetime.utcnow() - timedelta(days=7)  # At least 7 days old
        ).all()

        logger.info(f"Found {len(actions_to_measure)} manual actions ready for measurement")

        for action in actions_to_measure:
            try:
                measure_single_action(db, action)
                logger.info(f"Successfully measured manual action {action.id}")
            except Exception as e:
                logger.error(f"Error measuring action {action.id}: {str(e)}")
                continue

        db.commit()

    except Exception as e:
        logger.error(f"Error in measure_pending_manual_actions: {str(e)}")
        db.rollback()
    finally:
        db.close()


def measure_single_action(db: Session, action: ManualAction):
    """
    Measure the outcome of a single manual action by comparing before/after metrics.

    Args:
        db: Database session
        action: ManualAction to measure
    """
    # Calculate days since implementation
    days_since = (datetime.utcnow() - action.implementation_date).days

    if days_since < action.measurement_period:
        logger.info(f"Action {action.id} not ready yet. {days_since}/{action.measurement_period} days elapsed")
        return

    # Get metrics for the period BEFORE the action (7 days before implementation)
    before_start = action.implementation_date - timedelta(days=7)
    before_end = action.implementation_date

    # Get metrics for the period AFTER the action (measurement_period days after implementation)
    after_start = action.implementation_date
    after_end = action.implementation_date + timedelta(days=action.measurement_period)

    org_id = getattr(action, 'organization_id', None)

    # For keyword_insert actions, measure the specific keywords that were added
    if action.action_type == 'keyword_insert':
        keywords = action.action_details.get('keywords', []) if action.action_details else []
        if keywords:
            before_metrics = get_keyword_metrics(
                db, action.campaign_id, keywords,
                before_start, before_end, organization_id=org_id,
            )
            after_metrics = get_keyword_metrics(
                db, action.campaign_id, keywords,
                after_start, after_end, organization_id=org_id,
            )
        else:
            # Fallback to campaign metrics if no keywords specified
            before_metrics = get_campaign_metrics(db, action.campaign_id, before_start, before_end, organization_id=org_id)
            after_metrics = get_campaign_metrics(db, action.campaign_id, after_start, after_end, organization_id=org_id)
    else:
        # Fetch metrics from CampaignPerformance table for other action types
        before_metrics = get_campaign_metrics(
            db, action.campaign_id,
            before_start, before_end, organization_id=org_id,
        )

        after_metrics = get_campaign_metrics(
            db, action.campaign_id,
            after_start, after_end, organization_id=org_id,
        )

    # Update the manual action with actual metrics
    action.calls_before = before_metrics.get('calls', 0)
    action.calls_after = after_metrics.get('calls', 0)
    action.conversions_before = before_metrics.get('conversions', 0)
    action.conversions_after = after_metrics.get('conversions', 0)
    action.cost_before = before_metrics.get('cost', 0)
    action.cost_after = after_metrics.get('cost', 0)

    # Calculate impact score
    impact_score = calculate_impact_score(before_metrics, after_metrics, action.action_type)
    action.impact_score = impact_score

    # Determine success based on action type and metrics
    action.success = determine_success(
        before_metrics,
        after_metrics,
        action.action_type,
        impact_score
    )

    # Generate outcome notes
    action.outcome_notes = generate_outcome_notes(
        before_metrics,
        after_metrics,
        action.action_type,
        impact_score
    )

    # Update status
    action.measurement_date = datetime.utcnow()
    action.feedback_status = 'completed'

    logger.info(f"Action {action.id} measured. Success: {action.success}, Impact: {impact_score}")


def get_campaign_metrics(db: Session, campaign_id: int, start_date: datetime, end_date: datetime, organization_id: str = None) -> dict:
    """
    Get aggregated metrics for a campaign over a date range.

    Args:
        db: Database session
        campaign_id: Campaign ID
        start_date: Start date for metrics
        end_date: End date for metrics
        organization_id: Organization ID for tenant isolation

    Returns:
        Dict with aggregated metrics
    """
    try:
        # First try CampaignPerformance table
        campaign_filters = [
            CampaignPerformance.campaign_id == campaign_id,
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date,
        ]
        if organization_id:
            campaign_filters.append(CampaignPerformance.organization_id == organization_id)

        metrics = db.query(
            func.sum(CampaignPerformance.clicks).label('clicks'),
            func.sum(CampaignPerformance.conversions).label('conversions'),
            (func.sum(CampaignPerformance.cost_micros) / 1000000.0).label('cost'),  # Convert micros to dollars
            func.sum(CampaignPerformance.impressions).label('impressions'),
            func.sum(CampaignPerformance.conversion_value).label('conversion_value')
        ).filter(
            and_(*campaign_filters)
        ).first()

        if metrics and metrics.clicks is not None:
            return {
                'clicks': int(metrics.clicks or 0),
                'conversions': float(metrics.conversions or 0),
                'cost': float(metrics.cost or 0),
                'impressions': int(metrics.impressions or 0),
                'conversion_value': float(metrics.conversion_value or 0),
                'calls': int(metrics.conversions or 0),  # Using conversions as proxy for calls
                'ctr': float(metrics.clicks) / float(metrics.impressions) if metrics.impressions else 0,
                'conversion_rate': float(metrics.conversions) / float(metrics.clicks) if metrics.clicks else 0,
                'cpa': float(metrics.cost) / float(metrics.conversions) if metrics.conversions else 0,
                'roas': float(metrics.conversion_value) / float(metrics.cost) if metrics.cost else 0
            }

        # Fallback to AdGroupPerformance table if no data in CampaignPerformance
        adgroup_filters = [
            AdGroupPerformance.campaign_id == campaign_id,
            AdGroupPerformance.date >= start_date,
            AdGroupPerformance.date <= end_date,
        ]
        if organization_id:
            adgroup_filters.append(AdGroupPerformance.organization_id == organization_id)

        metrics = db.query(
            func.sum(AdGroupPerformance.clicks).label('clicks'),
            func.sum(AdGroupPerformance.conversions).label('conversions'),
            (func.sum(AdGroupPerformance.cost_micros) / 1000000.0).label('cost'),
            func.sum(AdGroupPerformance.impressions).label('impressions'),
            func.sum(AdGroupPerformance.conversion_value).label('conversion_value')
        ).filter(
            and_(*adgroup_filters)
        ).first()

        if metrics:
            return {
                'clicks': int(metrics.clicks or 0),
                'conversions': float(metrics.conversions or 0),
                'cost': float(metrics.cost or 0),
                'impressions': int(metrics.impressions or 0),
                'conversion_value': float(metrics.conversion_value or 0),
                'calls': int(metrics.conversions or 0),  # Using conversions as proxy for calls
                'ctr': float(metrics.clicks) / float(metrics.impressions) if metrics.impressions else 0,
                'conversion_rate': float(metrics.conversions) / float(metrics.clicks) if metrics.clicks else 0,
                'cpa': float(metrics.cost) / float(metrics.conversions) if metrics.conversions else 0,
                'roas': float(metrics.conversion_value) / float(metrics.cost) if metrics.cost else 0
            }

        # No data found
        return {
            'clicks': 0,
            'conversions': 0,
            'cost': 0,
            'impressions': 0,
            'conversion_value': 0,
            'calls': 0,
            'ctr': 0,
            'conversion_rate': 0,
            'cpa': 0,
            'roas': 0
        }

    except Exception as e:
        logger.error(f"Error fetching campaign metrics: {str(e)}")
        return {
            'clicks': 0,
            'conversions': 0,
            'cost': 0,
            'impressions': 0,
            'conversion_value': 0,
            'calls': 0,
            'ctr': 0,
            'conversion_rate': 0,
            'cpa': 0,
            'roas': 0
        }


def get_keyword_metrics(db: Session, campaign_id: int, keywords: list, start_date: datetime, end_date: datetime, organization_id: str = None) -> dict:
    """
    Get aggregated metrics for specific keywords in a campaign over a date range.

    Args:
        db: Database session
        campaign_id: Campaign ID
        keywords: List of keyword texts to measure
        start_date: Start date for metrics
        end_date: End date for metrics
        organization_id: Organization ID for tenant isolation

    Returns:
        Dict with aggregated metrics for the specified keywords
    """
    try:
        from app.models.sqlalchemy_models import KeywordPerformance

        # Query KeywordPerformance table for the specified keywords
        kw_filters = [
            KeywordPerformance.campaign_id == campaign_id,
            KeywordPerformance.keyword_text.in_(keywords),
            KeywordPerformance.date >= start_date,
            KeywordPerformance.date <= end_date,
        ]
        if organization_id:
            kw_filters.append(KeywordPerformance.organization_id == organization_id)

        metrics = db.query(
            func.sum(KeywordPerformance.clicks).label('clicks'),
            func.sum(KeywordPerformance.conversions).label('conversions'),
            func.sum(KeywordPerformance.cost_micros).label('cost_micros'),
            func.sum(KeywordPerformance.impressions).label('impressions'),
            func.sum(KeywordPerformance.conversion_value).label('conversion_value')
        ).filter(
            and_(*kw_filters)
        ).first()

        if metrics and (metrics.clicks or metrics.impressions):
            cost = float(metrics.cost_micros / 1000000.0) if metrics.cost_micros else 0
            return {
                'clicks': int(metrics.clicks or 0),
                'conversions': float(metrics.conversions or 0),
                'cost': cost,
                'impressions': int(metrics.impressions or 0),
                'conversion_value': float(metrics.conversion_value or 0),
                'calls': int(metrics.conversions or 0),
                'ctr': float(metrics.clicks) / float(metrics.impressions) if metrics.impressions else 0,
                'conversion_rate': float(metrics.conversions) / float(metrics.clicks) if metrics.clicks else 0,
                'cpa': cost / float(metrics.conversions) if metrics.conversions else 0,
                'roas': float(metrics.conversion_value) / cost if cost else 0
            }

        # No data found for keywords
        return {
            'clicks': 0,
            'conversions': 0,
            'cost': 0,
            'impressions': 0,
            'conversion_value': 0,
            'calls': 0,
            'ctr': 0,
            'conversion_rate': 0,
            'cpa': 0,
            'roas': 0
        }

    except Exception as e:
        logger.error(f"Error fetching keyword metrics: {str(e)}")
        return {
            'clicks': 0,
            'conversions': 0,
            'cost': 0,
            'impressions': 0,
            'conversion_value': 0,
            'calls': 0,
            'ctr': 0,
            'conversion_rate': 0,
            'cpa': 0,
            'roas': 0
        }


def calculate_impact_score(before_metrics: dict, after_metrics: dict, action_type: str) -> float:
    """
    Calculate impact score based on the type of action and metrics change.

    Args:
        before_metrics: Metrics before the action
        after_metrics: Metrics after the action
        action_type: Type of action taken

    Returns:
        Impact score (-1 to 1, where positive is good)
    """
    # Define key metrics for different action types
    key_metrics_map = {
        'keyword_pause': ['cost', 'cpa', 'roas'],
        'bid_adjustment': ['cpa', 'conversions', 'roas'],
        'budget_change': ['conversions', 'roas', 'impression_share'],
        'ad_copy_change': ['ctr', 'conversion_rate', 'cpa'],
        'landing_page_update': ['conversion_rate', 'cpa', 'bounce_rate'],
        'other': ['conversions', 'cpa', 'roas']
    }

    key_metrics = key_metrics_map.get(action_type, key_metrics_map['other'])

    impact_scores = []

    for metric in key_metrics:
        before_value = before_metrics.get(metric, 0)
        after_value = after_metrics.get(metric, 0)

        # Skip if no data
        if before_value == 0 and after_value == 0:
            continue

        # Calculate percentage change
        if before_value != 0:
            change = (after_value - before_value) / abs(before_value)
        else:
            change = 1 if after_value > 0 else 0

        # Invert for cost metrics (lower is better)
        if metric in ['cost', 'cpa']:
            change = -change

        # Cap at reasonable bounds
        change = max(-1, min(1, change))

        impact_scores.append(change)

    # Return average impact score
    if impact_scores:
        return sum(impact_scores) / len(impact_scores)
    else:
        return 0


def determine_success(before_metrics: dict, after_metrics: dict, action_type: str, impact_score: float) -> bool:
    """
    Determine if the action was successful based on metrics and impact score.

    Args:
        before_metrics: Metrics before the action
        after_metrics: Metrics after the action
        action_type: Type of action taken
        impact_score: Calculated impact score

    Returns:
        True if action was successful, False otherwise
    """
    # Consider action successful if:
    # 1. Impact score is positive and above threshold
    if impact_score > 0.05:  # 5% improvement threshold
        return True

    # 2. For keyword pause, success means reduced waste (lower cost with minimal conversion loss)
    if action_type == 'keyword_pause':
        cost_reduction = (before_metrics['cost'] - after_metrics['cost']) / before_metrics['cost'] if before_metrics['cost'] else 0
        conversion_loss = (before_metrics['conversions'] - after_metrics['conversions']) / before_metrics['conversions'] if before_metrics['conversions'] else 0

        # Success if cost reduced more than conversions lost
        if cost_reduction > 0 and cost_reduction > conversion_loss:
            return True

    # 3. For budget changes, success means better efficiency
    if action_type == 'budget_change':
        before_roas = before_metrics.get('roas', 0)
        after_roas = after_metrics.get('roas', 0)

        if after_roas > before_roas:
            return True

    return False


def generate_outcome_notes(before_metrics: dict, after_metrics: dict, action_type: str, impact_score: float) -> str:
    """
    Generate human-readable outcome notes for the action.

    Args:
        before_metrics: Metrics before the action
        after_metrics: Metrics after the action
        action_type: Type of action taken
        impact_score: Calculated impact score

    Returns:
        Outcome notes string
    """
    notes = []

    # Overall impact
    if impact_score > 0.1:
        notes.append(f"Strong positive impact ({impact_score:.1%} improvement)")
    elif impact_score > 0:
        notes.append(f"Moderate positive impact ({impact_score:.1%} improvement)")
    elif impact_score < -0.1:
        notes.append(f"Negative impact ({impact_score:.1%} decline)")
    else:
        notes.append("Minimal impact observed")

    # Key metrics changes
    metrics_changes = []

    # Conversions
    conv_before = before_metrics.get('conversions', 0)
    conv_after = after_metrics.get('conversions', 0)
    if conv_before > 0:
        conv_change = (conv_after - conv_before) / conv_before
        if abs(conv_change) > 0.05:
            metrics_changes.append(f"Conversions: {conv_change:+.1%}")

    # Cost
    cost_before = before_metrics.get('cost', 0)
    cost_after = after_metrics.get('cost', 0)
    if cost_before > 0:
        cost_change = (cost_after - cost_before) / cost_before
        if abs(cost_change) > 0.05:
            metrics_changes.append(f"Cost: {cost_change:+.1%}")

    # CPA
    cpa_before = before_metrics.get('cpa', 0)
    cpa_after = after_metrics.get('cpa', 0)
    if cpa_before > 0:
        cpa_change = (cpa_after - cpa_before) / cpa_before
        if abs(cpa_change) > 0.05:
            metrics_changes.append(f"CPA: {cpa_change:+.1%}")

    # ROAS
    roas_before = before_metrics.get('roas', 0)
    roas_after = after_metrics.get('roas', 0)
    if roas_before > 0:
        roas_change = (roas_after - roas_before) / roas_before
        if abs(roas_change) > 0.05:
            metrics_changes.append(f"ROAS: {roas_change:+.1%}")

    if metrics_changes:
        notes.append("Key changes: " + ", ".join(metrics_changes))

    # Action-specific insights
    if action_type == 'keyword_pause' and cost_after < cost_before * 0.9:
        notes.append("Successfully reduced wasted spend")
    elif action_type == 'bid_adjustment' and conv_after > conv_before * 1.1:
        notes.append("Bid adjustment improved conversion volume")
    elif action_type == 'ad_copy_change' and after_metrics.get('ctr', 0) > before_metrics.get('ctr', 0) * 1.1:
        notes.append("Ad copy change improved click-through rate")

    return ". ".join(notes)


@shared_task
def measure_manual_action_by_id(action_id: int):
    """
    Measure a specific manual action by ID.
    Can be triggered manually via API.

    Args:
        action_id: ID of the ManualAction to measure
    """
    db = next(get_db())

    try:
        action = db.query(ManualAction).filter(ManualAction.id == action_id).first()
        if not action:
            logger.error(f"Manual action {action_id} not found")
            return {"status": "error", "message": "Action not found"}

        measure_single_action(db, action)
        db.commit()

        return {
            "status": "success",
            "action_id": action_id,
            "success": action.success,
            "impact_score": action.impact_score,
            "outcome_notes": action.outcome_notes
        }

    except Exception as e:
        logger.error(f"Error measuring action {action_id}: {str(e)}")
        db.rollback()
        return {"status": "error", "message": str(e)}
    finally:
        db.close()