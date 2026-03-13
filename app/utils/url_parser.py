"""
Landing Page URL Parser

Extracts Google Ads tracking parameters (gclid, search term, keyword, UTM, etc.)
from landing page URLs. Used by the CTM call sync worker to attribute search terms
to calls and admits.
"""

from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse, parse_qs


@dataclass
class TrackingParams:
    """Tracking parameters extracted from a landing page URL."""
    gclid: Optional[str] = None
    search_term: Optional[str] = None
    keyword: Optional[str] = None
    matchtype: Optional[str] = None
    campaign_id: Optional[str] = None
    ad_group_id: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    utm_term: Optional[str] = None
    utm_content: Optional[str] = None
    gbraid: Optional[str] = None
    wbraid: Optional[str] = None


def parse_landing_url(url: str) -> TrackingParams:
    """
    Parse a landing page URL and extract all Google Ads tracking parameters.

    Handles:
    - Standard query parameters (?gclid=xxx&searchterm=xxx)
    - URL-encoded values
    - Case-insensitive parameter names
    - Multiple naming conventions (searchterm, search_term, q, utm_term)

    Args:
        url: The landing page URL to parse

    Returns:
        TrackingParams with extracted values (None for missing params)
    """
    if not url:
        return TrackingParams()

    try:
        parsed = urlparse(url)
        params = parse_qs(parsed.query, keep_blank_values=False)
    except Exception:
        return TrackingParams()

    def get_param(*keys: str) -> Optional[str]:
        """Get first matching parameter value, case-insensitive."""
        lower_params = {k.lower(): v for k, v in params.items()}
        for key in keys:
            val = lower_params.get(key.lower())
            if val and val[0].strip():
                return val[0].strip()
        return None

    return TrackingParams(
        gclid=get_param("gclid"),
        search_term=get_param("searchterm", "search_term", "q", "utm_term"),
        keyword=get_param("keyword", "kw"),
        matchtype=get_param("matchtype", "match_type"),
        campaign_id=get_param("campaignid", "campaign_id", "campid"),
        ad_group_id=get_param("adgroupid", "ad_group_id", "adgid"),
        utm_source=get_param("utm_source"),
        utm_medium=get_param("utm_medium"),
        utm_campaign=get_param("utm_campaign"),
        utm_term=get_param("utm_term"),
        utm_content=get_param("utm_content"),
        gbraid=get_param("gbraid"),
        wbraid=get_param("wbraid"),
    )
