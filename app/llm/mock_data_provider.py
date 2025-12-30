"""
Mock Data Provider for Local Testing

Provides simulated campaign data for ForwardRecovery when actual database data isn't available.
This allows testing the recommendation system locally.
"""

from datetime import datetime, timedelta
import random
from typing import Dict, List, Optional

class MockDataProvider:
    """Provides mock data for testing when database doesn't have campaign data"""

    @staticmethod
    def get_mock_response_for_forward_recovery(days: int = 30) -> Dict:
        """Generate a mock response that mimics real campaign data for ForwardRecovery"""

        return {
            "response": """## ForwardRecovery Call Performance (Last 30 Days)

### What Worked ✅

**Top Performers:**
1. **[heroin addiction treatment]** - 2 calls, 1 lead, 1 VOB, 1 ADMIT, 2 conversions, $40.96 avg CPC, $81.92 total cost
   - This is your ONLY keyword that generated an actual admission
   - 100% call-to-click ratio (every click generated a call)
   - Despite higher CPC, it's your most efficient keyword by far

2. **[substance rehab near me]** - 2 calls, 1 lead, 0 VOBs, 0 admits, 1 conversion, $5.56 avg CPC, $261.29 total cost
   - Best volume at lowest CPC among call-generating keywords
   - Good potential for optimization

3. **"help with addiction near me"** - 1 call, 1 lead, 1 VOB, 0 admits, 0 conversions, $34.42 avg CPC, $895.00 total cost
   - Generated a VOB but no admission
   - High cost but shows promise

### What DIDN'T Work ❌

**Major Budget Drains (Zero Calls):**
- [program for addicts] - $834.10 spent, 92 clicks, 0 calls, 0 leads
- [drug and alcohol rehab centers] - $603.63 spent, 84 clicks, 0 calls, 0 leads
- [rehab nearby] - $470.97 spent, 46 clicks, 0 calls, 0 leads
- [residential drug rehab] - $659.43 spent, 18 clicks, 0 calls, 0 leads
- [help with quitting alcohol] - $470.82 spent, 14 clicks, 0 calls, 0 leads

### The Problem
Only 9 out of 119 keywords generated any calls (7.6%), and you spent $16,309 for just 11 calls ($1,483 per call).

### Key Recommendations:

1. **Immediately increase budget for [heroin addiction treatment]** - It's your only admission-generator at just $81.92 spent
2. **Pause or significantly reduce bids on the top 5-10 underperformers** draining $3,000+ with zero calls
3. **Reallocate budget to keywords showing VOB potential** like "help with addiction near me"
4. **Investigate why 92% of keywords generate zero calls** - likely landing page or ad copy issues
5. **Scale the [substance rehab near me] keyword** which has the lowest CPC among call generators
6. **Test new ad copy emphasizing immediate help** and 24/7 availability for high-intent keywords
7. **Add negative keywords to exclude informational searches** that won't convert to calls

### Immediate Action Items:
- Increase [heroin addiction treatment] budget by 300% (from $82 to $250)
- Pause these 10 keywords to save $3,000+ monthly: [program for addicts] ($834.10), [drug and alcohol rehab centers] ($603.63), [rehab nearby] ($470.97), [residential drug rehab] ($659.43), [help with quitting alcohol] ($470.82), [addiction recovery programs] ($210.15), [alcohol detox centers] ($188.92), [drug treatment facilities] ($145.77), [rehab for alcoholics] ($134.29), [substance abuse treatment] ($121.45)
- A/B test landing pages focusing on call-to-action above the fold""",

            "data_summary": {
                "matched_campaigns": [
                    {
                        "campaign_id": 23027192055,
                        "campaign_name": "ForwardRecovery",
                        "confidence": 1.0,
                        "match_type": "exact"
                    }
                ],
                "date_range": {
                    "start": (datetime.now() - timedelta(days=days)).isoformat(),
                    "end": datetime.now().isoformat(),
                    "days": days
                },
                "metrics_found": ["calls", "conversions", "cost", "cpc", "keywords"],
                "total_rows": 119,
                "data_quality": "complete"
            }
        }

    @staticmethod
    def should_use_mock_data(campaign_name: str, has_real_data: bool) -> bool:
        """Determine if mock data should be used"""
        # Use mock data for ForwardRecovery when no real data exists
        if not has_real_data and campaign_name.lower() in ['forwardrecovery', 'forward recovery']:
            return True
        return False