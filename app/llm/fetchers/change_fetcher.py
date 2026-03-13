"""
Change Fetcher Mixin.

Provides methods for fetching Google Ads change history events
and conversion action configurations.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from loguru import logger

from app.models.sqlalchemy_models import (
    GoogleAdsChangeEvent,
    ConversionAction,
)


class ChangeFetcherMixin:
    """Mixin providing change event and conversion action fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_change_events(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
        limit: int = 200
    ) -> List[Dict]:
        """Fetch Google Ads change history events."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING GOOGLE_ADS_CHANGE_EVENTS")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(GoogleAdsChangeEvent).filter(
                GoogleAdsChangeEvent.change_date_time >= start_date,
                GoogleAdsChangeEvent.change_date_time <= end_date
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(GoogleAdsChangeEvent.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(GoogleAdsChangeEvent.campaign_id.in_(campaign_ids))

            if customer_ids:
                query = query.filter(GoogleAdsChangeEvent.customer_id.in_(customer_ids))

            query = query.order_by(GoogleAdsChangeEvent.change_date_time.desc()).limit(limit)

            events = query.all()

            logger.info(f"  Retrieved {len(events)} change events")
            logger.info("=" * 80)

            return [
                {
                    'change_date_time': e.change_date_time.isoformat() if e.change_date_time else None,
                    'change_resource_type': e.change_resource_type,
                    'resource_change_operation': e.resource_change_operation,
                    'user_email': e.user_email,
                    'client_type': e.client_type,
                    'campaign_id': e.campaign_id,
                    'campaign_name': e.campaign_name,
                    'ad_group_id': e.ad_group_id,
                    'ad_group_name': e.ad_group_name,
                    'asset_id': e.asset_id,
                    'asset_name': e.asset_name,
                    'changed_fields': e.changed_fields,
                    'old_resource': e.old_resource_json,
                    'new_resource': e.new_resource_json,
                }
                for e in events
            ]

        except Exception as e:
            logger.error(f"Error fetching change events: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_conversion_actions(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """Fetch conversion actions data.

        NOTE: conversion_actions is an account-level table — there is no campaign_id column.
        Rows represent conversion action totals for the entire Google Ads account, not
        individual campaigns. We scope by customer_id to at least restrict to the right
        account. The campaign_ids param is accepted for interface consistency but unused.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING CONVERSION_ACTIONS")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")
            logger.info("  NOTE: conversion_actions is account-level — no campaign_id filter possible")

            query = self.db.query(ConversionAction).filter(
                ConversionAction.date >= start_date,
                ConversionAction.date <= end_date
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(ConversionAction.organization_id == self.organization_id)

            if customer_ids:
                query = query.filter(ConversionAction.customer_id.in_(customer_ids))

            conversions = query.all()

            logger.info(f"  Retrieved {len(conversions)} rows from conversion_actions")
            logger.info("=" * 80)

            return [
                {
                    'conversion_action_id': c.conversion_action_id,
                    'conversion_action_name': c.conversion_action_name,
                    'conversion_action_category': c.conversion_action_category,
                    'conversion_action_type': c.conversion_action_type,
                    'conversion_action_origin': c.conversion_action_origin,
                    'primary_for_goal': c.primary_for_goal,
                    'counting_type': c.counting_type,
                    'attribution_model': c.attribution_model,
                    'date': c.date.isoformat() if c.date else None,
                    'all_conversions': float(c.all_conversions) if c.all_conversions else 0,
                    'all_conversions_value': float(c.all_conversions_value) if c.all_conversions_value else 0,
                }
                for c in conversions
            ]

        except Exception as e:
            logger.error(f"Error fetching conversion actions: {str(e)}")
            self.db.rollback()  # Rollback failed transaction
            return []
