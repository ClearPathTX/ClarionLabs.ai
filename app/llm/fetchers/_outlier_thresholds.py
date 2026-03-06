"""
Outlier detection thresholds for Google Ads metrics.

A single source of truth so both campaign_fetcher and keyword_fetcher
stay in sync without duplication. Adjust here to change behavior everywhere.
"""

CPA_OUTLIER_THRESHOLD = 5_000.0  # $5,000 — above this, CPA skews account-wide averages
CPC_OUTLIER_THRESHOLD = 500.0    # $500  — above this, CPC is almost certainly bad data
CTR_MAX_VALID = 100.0            # 100%  — strictly above this is mathematically impossible
