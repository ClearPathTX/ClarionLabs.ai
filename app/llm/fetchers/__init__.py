"""
Fetcher mixins for the Enhanced Data Fetcher and Meta Data Fetcher.

Each mixin provides domain-specific data fetching methods that
can be composed into the main EnhancedDataFetcher or MetaDataFetcher class.
"""

# Google Ads fetcher mixins
from app.llm.fetchers.campaign_fetcher import CampaignFetcherMixin
from app.llm.fetchers.keyword_fetcher import KeywordFetcherMixin
from app.llm.fetchers.call_fetcher import CallFetcherMixin
from app.llm.fetchers.search_term_fetcher import SearchTermFetcherMixin
from app.llm.fetchers.crm_fetcher import CrmFetcherMixin
from app.llm.fetchers.admission_fetcher import AdmissionFetcherMixin
from app.llm.fetchers.geographic_fetcher import GeographicFetcherMixin
from app.llm.fetchers.funnel_fetcher import FunnelFetcherMixin
from app.llm.fetchers.ad_fetcher import AdFetcherMixin
from app.llm.fetchers.change_fetcher import ChangeFetcherMixin

# CTM + Salesforce + Cross-Attribution fetcher mixins
from app.llm.fetchers.ctm_fetcher import CTMFetcherMixin
from app.llm.fetchers.salesforce_fetcher import SalesforceFetcherMixin
from app.llm.fetchers.cross_attribution_fetcher import CrossAttributionFetcherMixin

# Meta Ads fetcher mixins
from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin
from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
from app.llm.fetchers.meta_attribution_fetcher import MetaAttributionFetcherMixin
from app.llm.fetchers.meta_change_event_fetcher import MetaChangeEventFetcherMixin

__all__ = [
    # Google Ads
    "CampaignFetcherMixin",
    "KeywordFetcherMixin",
    "CallFetcherMixin",
    "SearchTermFetcherMixin",
    "CrmFetcherMixin",
    "AdmissionFetcherMixin",
    "GeographicFetcherMixin",
    "FunnelFetcherMixin",
    "AdFetcherMixin",
    "ChangeFetcherMixin",
    # CTM + Salesforce + Cross-Attribution
    "CTMFetcherMixin",
    "SalesforceFetcherMixin",
    "CrossAttributionFetcherMixin",
    # Meta Ads
    "MetaCampaignFetcherMixin",
    "MetaCreativeFetcherMixin",
    "MetaAttributionFetcherMixin",
    "MetaChangeEventFetcherMixin",
]
