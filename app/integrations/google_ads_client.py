"""
Google Ads API Client

Handles authentication and API calls to Google Ads API.
Pulls real-time keyword status, bid information, and budget data.
"""
from typing import Optional, List, Dict, Any
from loguru import logger
import os

# Note: This requires: pip install google-ads
# See: https://developers.google.com/google-ads/api/docs/client-libs/python


class GoogleAdsClient:
    """
    Client for interacting with Google Ads API.

    Handles:
    - Keyword status (enabled/paused/removed)
    - Bid adjustments
    - Budget information
    - Ad group performance
    """

    def __init__(
        self,
        developer_token: str,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        customer_id: str,
        login_customer_id: Optional[str] = None
    ):
        """
        Initialize Google Ads Client.

        Args:
            developer_token: Google Ads API developer token
            client_id: OAuth 2.0 Client ID
            client_secret: OAuth 2.0 Client Secret
            refresh_token: OAuth 2.0 Refresh Token
            customer_id: Google Ads customer ID (without hyphens)
            login_customer_id: MCC customer ID if using manager account (optional)
        """
        self.developer_token = developer_token
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.customer_id = customer_id
        self.login_customer_id = login_customer_id

        self._client = None
        self._initialize_client()

    def _initialize_client(self):
        """Initialize the Google Ads client"""
        try:
            from google.ads.googleads.client import GoogleAdsClient as GAdsClient
        except ImportError:
            logger.error("google-ads library not installed. Run: pip install google-ads")
            raise ImportError(
                "Please install google-ads library: pip install google-ads"
            )

        try:
            self._client = GAdsClient.load_from_dict({
                "developer_token": self.developer_token,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "use_proto_plus": True,
            })
            logger.info("✓ Google Ads client initialized successfully")
        except Exception as e:
            logger.error(f"✗ Failed to initialize Google Ads client: {e}")
            raise

    def get_keyword_status(self, keyword_text: str, campaign_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Get the current status of a keyword from Google Ads.

        Args:
            keyword_text: The keyword text to search for
            campaign_name: Optional campaign name to narrow search

        Returns:
            Dictionary with:
            - found: bool (keyword found or not)
            - status: str ('enabled', 'paused', 'removed')
            - bid: float (bid amount if available)
            - ad_group_id: int
            - ad_group_name: str
            - campaign_id: int
            - campaign_name: str
            - quality_score: int
            - estimate_first_page_cpc: float
        """
        try:
            if not self._client:
                return {"found": False, "error": "Client not initialized"}

            ga_service = self._client.get_service("GoogleAdsService")

            # Build GAQL query to find keyword
            query = f"""
                SELECT
                    ad_group_criterion.criterion_id,
                    ad_group_criterion.keyword.text,
                    ad_group_criterion.status,
                    ad_group_criterion.effective_cpc_bid_micros,
                    ad_group.id,
                    ad_group.name,
                    campaign.id,
                    campaign.name,
                    metrics.quality_score,
                    ad_group_criterion.estimate_params.keyword.match_type,
                    ad_group_criterion.effective_cpc_bid_micros
                FROM keyword_view
                WHERE
                    ad_group_criterion.keyword.text = '{keyword_text}'
                    AND campaign.status != REMOVED
            """

            if campaign_name:
                query += f" AND campaign.name = '{campaign_name}'"

            logger.info(f"Querying Google Ads for keyword: {keyword_text}")

            results = ga_service.search_stream(
                customer_id=self.customer_id,
                query=query
            )

            keywords_found = []
            for batch in results:
                for row in batch.results:
                    keyword_info = {
                        "found": True,
                        "keyword_text": row.ad_group_criterion.keyword.text,
                        "status": self._parse_status(row.ad_group_criterion.status),
                        "bid_micros": row.ad_group_criterion.effective_cpc_bid_micros,
                        "bid_dollars": row.ad_group_criterion.effective_cpc_bid_micros / 1_000_000,
                        "ad_group_id": row.ad_group.id,
                        "ad_group_name": row.ad_group.name,
                        "campaign_id": row.campaign.id,
                        "campaign_name": row.campaign.name,
                        "quality_score": row.metrics.quality_score or None,
                    }
                    keywords_found.append(keyword_info)

            if not keywords_found:
                return {"found": False, "error": f"Keyword '{keyword_text}' not found"}

            # Return first match or all if multiple
            if len(keywords_found) == 1:
                return keywords_found[0]
            else:
                return {
                    "found": True,
                    "multiple_matches": keywords_found,
                    "count": len(keywords_found)
                }

        except Exception as e:
            logger.error(f"Error querying keyword status: {e}")
            return {"found": False, "error": str(e)}

    def get_ad_group_keywords(self, ad_group_id: int) -> List[Dict[str, Any]]:
        """
        Get all keywords in an ad group with their status.

        Args:
            ad_group_id: Google Ads ad group ID

        Returns:
            List of keyword dictionaries with status, bid, etc.
        """
        try:
            if not self._client:
                return []

            ga_service = self._client.get_service("GoogleAdsService")

            query = f"""
                SELECT
                    ad_group_criterion.criterion_id,
                    ad_group_criterion.keyword.text,
                    ad_group_criterion.status,
                    ad_group_criterion.effective_cpc_bid_micros
                FROM keyword_view
                WHERE
                    ad_group.id = {ad_group_id}
                    AND campaign.status != REMOVED
            """

            logger.info(f"Fetching keywords for ad group {ad_group_id}")

            results = ga_service.search_stream(
                customer_id=self.customer_id,
                query=query
            )

            keywords = []
            for batch in results:
                for row in batch.results:
                    keywords.append({
                        "keyword_text": row.ad_group_criterion.keyword.text,
                        "status": self._parse_status(row.ad_group_criterion.status),
                        "bid_dollars": row.ad_group_criterion.effective_cpc_bid_micros / 1_000_000 if row.ad_group_criterion.effective_cpc_bid_micros else None,
                    })

            return keywords

        except Exception as e:
            logger.error(f"Error fetching ad group keywords: {e}")
            return []

    def is_keyword_paused(self, keyword_text: str) -> bool:
        """
        Quick check: Is a keyword paused in Google Ads?

        Args:
            keyword_text: The keyword to check

        Returns:
            True if paused, False otherwise
        """
        result = self.get_keyword_status(keyword_text)

        if result.get("found"):
            return result.get("status") == "paused"

        return False

    def get_campaign_budget(self, campaign_id: int) -> Optional[Dict[str, Any]]:
        """
        Get campaign budget information.

        Args:
            campaign_id: Google Ads campaign ID

        Returns:
            Dictionary with budget info or None
        """
        try:
            if not self._client:
                return None

            ga_service = self._client.get_service("GoogleAdsService")

            query = f"""
                SELECT
                    campaign.id,
                    campaign.name,
                    campaign_budget.id,
                    campaign_budget.amount_micros,
                    campaign_budget.status
                FROM campaign
                WHERE campaign.id = {campaign_id}
            """

            logger.info(f"Fetching budget for campaign {campaign_id}")

            results = ga_service.search_stream(
                customer_id=self.customer_id,
                query=query
            )

            for batch in results:
                for row in batch.results:
                    return {
                        "campaign_id": row.campaign.id,
                        "campaign_name": row.campaign.name,
                        "budget_id": row.campaign_budget.id,
                        "budget_micros": row.campaign_budget.amount_micros,
                        "budget_dollars": row.campaign_budget.amount_micros / 1_000_000,
                        "budget_status": str(row.campaign_budget.status),
                    }

            return None

        except Exception as e:
            logger.error(f"Error fetching campaign budget: {e}")
            return None

    def get_keyword_by_criterion_id(
        self,
        customer_id: str,
        ad_group_id: str,
        criterion_id: str
    ) -> Optional[Dict[str, Any]]:
        """
        Look up keyword text and details by criterion ID.

        This is used by change history to resolve criterion IDs to human-readable
        keyword text.

        Args:
            customer_id: Google Ads customer ID (without hyphens)
            ad_group_id: Ad group ID
            criterion_id: The criterion ID to look up

        Returns:
            Dictionary with keyword info or None if not found
        """
        try:
            if not self._client:
                return None

            ga_service = self._client.get_service("GoogleAdsService")

            # Query for the specific ad group criterion by ID
            query = f"""
                SELECT
                    ad_group_criterion.criterion_id,
                    ad_group_criterion.keyword.text,
                    ad_group_criterion.keyword.match_type,
                    ad_group_criterion.status,
                    ad_group.name,
                    campaign.name
                FROM ad_group_criterion
                WHERE
                    ad_group_criterion.criterion_id = {criterion_id}
                    AND ad_group.id = {ad_group_id}
                LIMIT 1
            """

            logger.info(f"Looking up criterion {criterion_id} in ad group {ad_group_id}")

            results = ga_service.search_stream(
                customer_id=customer_id,
                query=query
            )

            for batch in results:
                for row in batch.results:
                    match_type = str(row.ad_group_criterion.keyword.match_type).replace('KeywordMatchType.', '')
                    return {
                        "found": True,
                        "keyword_text": row.ad_group_criterion.keyword.text,
                        "match_type": match_type,
                        "status": self._parse_status(row.ad_group_criterion.status),
                        "ad_group_name": row.ad_group.name,
                        "campaign_name": row.campaign.name,
                        "criterion_id": criterion_id
                    }

            # If keyword query returns nothing, try as a generic criterion
            # (could be audience, placement, etc.)
            return None

        except Exception as e:
            logger.debug(f"Could not look up criterion {criterion_id}: {e}")
            return None

    def _parse_status(self, status_enum) -> str:
        """Convert Google Ads status enum to string"""
        status_str = str(status_enum).lower()

        if 'enabled' in status_str:
            return 'enabled'
        elif 'paused' in status_str:
            return 'paused'
        elif 'removed' in status_str:
            return 'removed'
        else:
            return status_str


def get_google_ads_client(
    organization_id: Optional[str] = None,
    customer_id: Optional[str] = None,
) -> Optional[GoogleAdsClient]:
    """
    Factory function to create Google Ads client from environment variables.

    Args:
        organization_id: If supplied and the org is the demo org, returns None
            without initializing a client — demo sessions must never trigger
            real Google Ads API calls.
        customer_id: If supplied and matches the demo customer ID, returns None.
            Use when org context isn't plumbed but the customer ID is known.

    Required environment variables:
    - GOOGLE_ADS_DEVELOPER_TOKEN
    - GOOGLE_ADS_CLIENT_ID
    - GOOGLE_ADS_CLIENT_SECRET
    - GOOGLE_ADS_REFRESH_TOKEN
    - GOOGLE_ADS_CUSTOMER_ID
    - GOOGLE_ADS_LOGIN_CUSTOMER_ID (optional, for MCC accounts)

    Returns:
        GoogleAdsClient instance or None if credentials not configured or org is demo
    """
    # Import locally to avoid a circular import at module load time
    from app.services.demo_service import is_demo_org, is_demo_customer_id

    if organization_id and is_demo_org(organization_id):
        logger.info("Skipping Google Ads client init: demo organization")
        return None
    if is_demo_customer_id(customer_id):
        logger.info("Skipping Google Ads client init: demo customer_id")
        return None

    try:
        developer_token = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN")
        client_id = os.getenv("GOOGLE_ADS_CLIENT_ID")
        client_secret = os.getenv("GOOGLE_ADS_CLIENT_SECRET")
        refresh_token = os.getenv("GOOGLE_ADS_REFRESH_TOKEN")
        customer_id = os.getenv("GOOGLE_ADS_CUSTOMER_ID")
        login_customer_id = os.getenv("GOOGLE_ADS_LOGIN_CUSTOMER_ID")

        # Check if all required credentials are present
        if not all([developer_token, client_id, client_secret, refresh_token, customer_id]):
            logger.warning(
                "Google Ads credentials not fully configured. "
                "Set GOOGLE_ADS_DEVELOPER_TOKEN, GOOGLE_ADS_CLIENT_ID, "
                "GOOGLE_ADS_CLIENT_SECRET, GOOGLE_ADS_REFRESH_TOKEN, "
                "and GOOGLE_ADS_CUSTOMER_ID in .env file"
            )
            return None

        return GoogleAdsClient(
            developer_token=developer_token,
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
            customer_id=customer_id,
            login_customer_id=login_customer_id
        )

    except Exception as e:
        logger.error(f"Error creating Google Ads client: {e}")
        return None
