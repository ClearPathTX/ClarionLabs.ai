"""
Change Fetcher Mixin.

Provides methods for fetching Google Ads change history events,
change status records, and conversion action configurations.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from sqlalchemy import text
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

        Supports campaign-level filtering when campaign_id is populated.
        Falls back to account-level (customer_id) scoping for legacy rows
        that don't have campaign_id set.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING CONVERSION_ACTIONS")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(ConversionAction).filter(
                ConversionAction.date >= start_date,
                ConversionAction.date <= end_date
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(ConversionAction.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(ConversionAction.campaign_id.in_(campaign_ids))
            elif customer_ids:
                query = query.filter(ConversionAction.customer_id.in_(customer_ids))

            conversions = query.all()

            logger.info(f"  Retrieved {len(conversions)} rows from conversion_actions")
            logger.info("=" * 80)

            rows = [
                {
                    'campaign_id': c.campaign_id,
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

            # Pre-compute totals by conversion action name so Claude doesn't
            # have to sum daily rows (avoids arithmetic errors).
            totals: Dict[str, float] = {}
            for r in rows:
                name = r['conversion_action_name']
                totals[name] = totals.get(name, 0) + r['all_conversions']

            if totals:
                logger.info(f"  Conversion action totals: {totals}")

            return {
                'totals_by_action': totals,
                'daily_rows': rows,
            }

        except Exception as e:
            logger.error(f"Error fetching conversion actions: {str(e)}")
            self.db.rollback()  # Rollback failed transaction
            return []

    async def fetch_change_status(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
        limit: int = 200,
    ) -> List[Dict]:
        """Fetch Google Ads change status records.

        Tracks resource status changes (campaign enabled/paused, ad group changes, etc.)
        from the google_ads_change_status table. No ORM model — uses raw SQL.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING GOOGLE_ADS_CHANGE_STATUS")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            params: Dict = {
                "start_date": start_date,
                "end_date": end_date,
                "limit": limit,
            }

            sql = """
                SELECT
                    customer_id,
                    resource_name,
                    resource_type,
                    resource_status,
                    last_change_date_time,
                    campaign_id,
                    campaign_name,
                    campaign_resource,
                    ad_group_id,
                    ad_group_name,
                    ad_group_resource
                FROM google_ads_change_status
                WHERE last_change_date_time >= :start_date
                  AND last_change_date_time <= :end_date
            """

            if getattr(self, 'organization_id', None):
                sql += "\n                  AND organization_id = :org_id"
                params["org_id"] = self.organization_id

            if campaign_ids:
                sql += "\n                  AND campaign_id = ANY(:campaign_ids)"
                params["campaign_ids"] = campaign_ids

            if customer_ids:
                sql += "\n                  AND customer_id = ANY(:customer_ids)"
                params["customer_ids"] = customer_ids

            sql += """
                ORDER BY last_change_date_time DESC
                LIMIT :limit
            """

            rows = self.db.execute(text(sql), params).fetchall()

            logger.info(f"  Retrieved {len(rows)} change status records")
            logger.info("=" * 80)

            return [
                {
                    'customer_id': row[0],
                    'resource_name': row[1],
                    'resource_type': row[2],
                    'resource_status': row[3],
                    'last_change_date_time': row[4].isoformat() if row[4] else None,
                    'campaign_id': row[5],
                    'campaign_name': row[6],
                    'campaign_resource': row[7],
                    'ad_group_id': row[8],
                    'ad_group_name': row[9],
                    'ad_group_resource': row[10],
                }
                for row in rows
            ]

        except Exception as e:
            logger.error(f"Error fetching change status: {str(e)}")
            self.db.rollback()
            return []
