"""
Google Ads Service Layer

Provides high-level interface for checking keyword status and validating recommendations against Google Ads data.
"""
from typing import Optional, Dict, Any, List
from loguru import logger

from app.integrations.google_ads_client import get_google_ads_client, GoogleAdsClient


class GoogleAdsService:
    """
    Service for interacting with Google Ads for recommendation validation.

    Checks whether actions have already been taken in Google Ads to prevent
    duplicate recommendations.
    """

    @staticmethod
    def is_keyword_paused(
        keyword_text: str,
        campaign_name: Optional[str] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[bool]:
        """
        Check if a keyword is paused in Google Ads.

        Args:
            keyword_text: The keyword to check
            campaign_name: Optional campaign name to narrow search
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            True if paused, False if enabled, None if not found or error
        """
        try:
            client = get_google_ads_client(organization_id=organization_id)
            if not client:
                logger.warning("Google Ads client not configured, skipping pause check")
                return None

            result = client.is_keyword_paused(keyword_text)

            if result:
                logger.info(f"Keyword '{keyword_text}' is paused in Google Ads")
            else:
                logger.info(f"Keyword '{keyword_text}' is enabled in Google Ads")

            return result

        except Exception as e:
            logger.error(f"Error checking keyword pause status in Google Ads: {e}")
            return None

    @staticmethod
    def get_keyword_status(
        keyword_text: str,
        campaign_name: Optional[str] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Get complete keyword status information from Google Ads.

        Args:
            keyword_text: The keyword to look up
            campaign_name: Optional campaign name to narrow search
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            Dictionary with keyword status info or None if not found/error
        """
        try:
            client = get_google_ads_client(organization_id=organization_id)
            if not client:
                logger.warning("Google Ads client not configured, skipping status check")
                return None

            result = client.get_keyword_status(keyword_text, campaign_name)

            if result.get("found"):
                logger.info(
                    f"Found keyword '{keyword_text}' in Google Ads: "
                    f"status={result.get('status')}, "
                    f"bid=${result.get('bid_dollars', 'N/A')}"
                )
                return result
            else:
                logger.info(f"Keyword '{keyword_text}' not found in Google Ads")
                return None

        except Exception as e:
            logger.error(f"Error fetching keyword status from Google Ads: {e}")
            return None

    @staticmethod
    def validate_pause_recommendation(
        keyword_text: str,
        campaign_name: Optional[str] = None,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validate whether a "pause keyword" recommendation should proceed.

        Checks if the keyword is already paused in Google Ads.

        Args:
            keyword_text: The keyword to validate
            campaign_name: Optional campaign name to narrow search
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            Dictionary with:
            - valid: bool (True if recommendation should proceed)
            - reason: str (explanation)
            - current_status: str or None (current status in Google Ads if found)
        """
        try:
            status_info = GoogleAdsService.get_keyword_status(
                keyword_text, campaign_name, organization_id=organization_id
            )

            if status_info is None:
                # Keyword not found - can't validate, allow recommendation to proceed
                return {
                    "valid": True,
                    "reason": "Keyword not found in Google Ads, recommendation can proceed",
                    "current_status": None
                }

            current_status = status_info.get("status")

            if current_status == "paused":
                # Already paused - don't recommend again
                return {
                    "valid": False,
                    "reason": f"Keyword '{keyword_text}' is already paused in Google Ads",
                    "current_status": current_status
                }
            elif current_status == "enabled":
                # Not paused - recommendation is valid
                return {
                    "valid": True,
                    "reason": f"Keyword '{keyword_text}' is currently enabled and can be paused",
                    "current_status": current_status
                }
            else:
                # Unknown status - allow recommendation but log
                logger.warning(f"Unknown status for keyword '{keyword_text}': {current_status}")
                return {
                    "valid": True,
                    "reason": f"Keyword status unknown ({current_status}), recommendation can proceed with caution",
                    "current_status": current_status
                }

        except Exception as e:
            logger.error(f"Error validating pause recommendation: {e}")
            # On error, allow recommendation to proceed but log the issue
            return {
                "valid": True,
                "reason": f"Could not validate against Google Ads: {str(e)}",
                "current_status": None
            }

    @staticmethod
    def validate_bid_adjustment_recommendation(
        keyword_text: str,
        campaign_name: Optional[str] = None,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validate whether a "bid adjustment" recommendation should proceed.

        Checks if the keyword exists in Google Ads (must exist to adjust bid).

        Args:
            keyword_text: The keyword to validate
            campaign_name: Optional campaign name to narrow search
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            Dictionary with:
            - valid: bool (True if recommendation should proceed)
            - reason: str (explanation)
            - current_bid: float or None (current bid in Google Ads if found)
            - current_status: str or None (current status in Google Ads if found)
        """
        try:
            status_info = GoogleAdsService.get_keyword_status(
                keyword_text, campaign_name, organization_id=organization_id
            )

            if status_info is None:
                # Keyword not found - can't adjust bid on non-existent keyword
                return {
                    "valid": False,
                    "reason": f"Keyword '{keyword_text}' not found in Google Ads, cannot adjust bid",
                    "current_bid": None,
                    "current_status": None
                }

            current_bid = status_info.get("bid_dollars")
            current_status = status_info.get("status")

            if current_status == "paused":
                # Paused keywords can be bid adjusted but warn user
                return {
                    "valid": True,
                    "reason": f"Keyword '{keyword_text}' is paused but can still have bid adjusted",
                    "current_bid": current_bid,
                    "current_status": current_status
                }
            else:
                # Active keyword - full validation
                return {
                    "valid": True,
                    "reason": f"Keyword '{keyword_text}' found and {current_status}",
                    "current_bid": current_bid,
                    "current_status": current_status
                }

        except Exception as e:
            logger.error(f"Error validating bid adjustment recommendation: {e}")
            return {
                "valid": False,
                "reason": f"Could not validate against Google Ads: {str(e)}",
                "current_bid": None,
                "current_status": None
            }

    @staticmethod
    def get_ad_group_keywords(
        ad_group_id: int,
        organization_id: Optional[str] = None,
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Get all keywords in an ad group from Google Ads.

        Args:
            ad_group_id: Google Ads ad group ID
            organization_id: Pass to short-circuit for demo orgs

        Returns:
            List of keyword dicts with status/bid info, or None if error
        """
        try:
            client = get_google_ads_client(organization_id=organization_id)
            if not client:
                logger.warning("Google Ads client not configured, skipping ad group keywords fetch")
                return None

            keywords = client.get_ad_group_keywords(ad_group_id)
            logger.info(f"Fetched {len(keywords)} keywords from ad group {ad_group_id}")
            return keywords

        except Exception as e:
            logger.error(f"Error fetching ad group keywords: {e}")
            return None


def is_keyword_paused_in_google_ads(
    keyword_text: str,
    organization_id: Optional[str] = None,
) -> bool:
    """
    Quick helper to check if a keyword is paused in Google Ads.

    Args:
        keyword_text: The keyword to check
        organization_id: Pass to short-circuit for demo orgs

    Returns:
        True if paused, False otherwise (defaults to False on error)
    """
    result = GoogleAdsService.is_keyword_paused(keyword_text, organization_id=organization_id)
    return result is True
