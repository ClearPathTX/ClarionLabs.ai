"""
Query Parser for Marketing Analyst Chatbot

Extracts structured information from natural language queries:
- Facility/Campaign names
- Date ranges
- Metrics requested
- Report types
"""

import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dateutil import parser as date_parser
from loguru import logger


class QueryParser:
    """
    Parses natural language queries to extract structured data.

    Examples:
    - "Give me Wellnesshaven metric report for oct 17-24"
    - "Show Serenity Lodge performance last week"
    - "Compare Recovery Center vs Healing Haven for September"
    """

    # Common date patterns
    DATE_PATTERNS = [
        # "all time", "of all time", "ever", "all available data"
        (r'(all\s+time|of\s+all\s+time|ever|all\s+available|historical|entire\s+history)', 'all_time'),
        # "last 7 days", "last 14 days", "past 30 days"
        (r'(?:last|past|previous)\s+(\d+)\s+days?', 'last_n_days'),
        # "last 2 weeks", "last 3 weeks", "past 2 weeks"
        (r'(?:last|past|previous)\s+(\d+)\s+weeks?', 'last_n_weeks'),
        # "2024-10-17 to 2024-10-24", "from 2024-10-17 to 2024-10-24"
        (r'(?:from\s+)?(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})', 'iso_range'),
        # "nov 3 - nov 7", "november 3 to november 7" (month repeated)
        (r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})\s*(?:-|to)\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})', 'month_range_repeated'),
        # "oct 17-24", "oct 17 - 24", "october 17-24"
        (r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})\s*-\s*(\d{1,2})', 'month_range'),
        # "last week", "this week", "past week"
        (r'(last|this|past)\s+(week|month|quarter|year)', 'relative_period'),
        # "7 days ago", "30 days ago"
        (r'(\d+)\s+days?\s+ago', 'days_ago'),
        # "yesterday", "today"
        (r'(yesterday|today)', 'simple_date'),
        # "september 2024", "sept 2024"
        (r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})', 'month_year'),
    ]

    # Known campaign mappings for when database doesn't have data
    KNOWN_CAMPAIGNS = {
        'forwardrecovery': {'id': 23027192055, 'name': 'ForwardRecovery'},
        'forward recovery': {'id': 23027192055, 'name': 'ForwardRecovery'},
        'forward-recovery': {'id': 23027192055, 'name': 'ForwardRecovery'},
        'forward_recovery': {'id': 23027192055, 'name': 'ForwardRecovery'},
        'wellnesshaven': {'id': 7301077867, 'name': 'WellnessHaven'},
        'wellness haven': {'id': 7301077867, 'name': 'WellnessHaven'},
    }

    # Account/Customer ID mappings - maps account names to customer_ids
    KNOWN_ACCOUNTS = {
        # Account 3330954191 - VP/SA/Magnified campaigns
        'magnified': {'customer_id': 3330954191, 'name': 'Magnified Account'},
        'vp account': {'customer_id': 3330954191, 'name': 'VP Account'},
        'sa account': {'customer_id': 3330954191, 'name': 'SA Account'},
        'kratom': {'customer_id': 3330954191, 'name': 'Kratom Account'},

        # Account 3362544966 - Wellness Haven
        'wellness haven account': {'customer_id': 3362544966, 'name': 'Wellness Haven Account'},

        # Account 4505060346 - Forward Recovery
        'forward recovery account': {'customer_id': 4505060346, 'name': 'Forward Recovery Account'},
        'fr account': {'customer_id': 4505060346, 'name': 'Forward Recovery Account'},

        # Account 4777502421 - Golden Road / CPTS
        'golden road': {'customer_id': 4777502421, 'name': 'Golden Road Account'},
        'goldenroad': {'customer_id': 4777502421, 'name': 'Golden Road Account'},
        'golden road account': {'customer_id': 4777502421, 'name': 'Golden Road Account'},
        'cpts account': {'customer_id': 4777502421, 'name': 'CPTS Account'},

        # Account 5700925913 - Flagler / FHW
        'flagler account': {'customer_id': 5700925913, 'name': 'Flagler Account'},
        'fhw': {'customer_id': 5700925913, 'name': 'FHW Account'},
        'fhw account': {'customer_id': 5700925913, 'name': 'FHW Account'},

        # Account 7525788799 - CPTS Search
        'cpts search account': {'customer_id': 7525788799, 'name': 'CPTS Search Account'},

        # Account 9149218445 - Flagler NonBranded
        'flagler nonbranded account': {'customer_id': 9149218445, 'name': 'Flagler NonBranded Account'},
    }

    # Common metric keywords
    METRIC_KEYWORDS = {
        'performance': ['performance', 'metrics', 'stats', 'statistics'],
        'conversions': ['conversion', 'conversions', 'leads', 'admissions'],
        'cost': ['cost', 'spend', 'cpa', 'cpc'],
        'budget': ['budget', 'budget amount', 'budget utilization', 'spending'],
        'roas': ['roas', 'roi', 'return'],
        'clicks': ['clicks', 'traffic', 'visitors'],
        'impressions': ['impressions', 'views', 'reach'],
        'impression_share': ['impression share', 'search impression share', 'impression share data', 'lost impression share', 'top impression share'],
        'ctr': ['ctr', 'click rate', 'click-through'],
        'quality': ['quality', 'quality score'],
        'keywords': ['keyword', 'keywords'],
        'search_terms': ['search term', 'search terms', 'search query', 'search queries', 'user search', 'what users search', 'what people search', 'what are people searching', 'actual searches', 'real searches', 'user queries'],
        'keyword_recommendations': ['keyword recommend', 'add keyword', 'new keyword', 'keyword opportunity', 'keyword suggestions', 'keywords to add', 'what keywords', 'which keywords', 'turn into keyword', 'should be keyword', 'convert to keyword', 'promote to keyword'],
        'negative_keywords': ['negative keyword', 'block keyword', 'pause keyword', 'stop keyword', 'exclude keyword', 'keywords to block', 'keywords to pause', 'not producing', 'wasting money', 'wasted spend', 'zero conversion', '0 conversion', 'no conversion', 'should be negative', 'waste', 'wasteful', 'not converting', 'poor performing search'],
        'ad_groups': ['ad group', 'ad groups', 'adgroup', 'adgroups', 'ad-group', 'ad-groups'],
        'ad_copy': ['ad copy', 'ad headline', 'ad text', 'ad description', 'headline', 'ad creative'],
        'ads': ['ad', 'ads', 'advertisement', 'advertisements', 'ad performance'],
        'calls': ['call', 'calls', 'call time', 'call times', 'call duration', 'phone', 'duration', 'state'],
        'changes': ['change', 'changes', 'change history', 'changed', 'modified', 'modifications', 'who changed', 'what changed', 'edits', 'updates', 'updated', 'paused', 'enabled', 'removed', 'created', 'bid change', 'budget change', 'campaign change']
    }

    # Report type keywords
    REPORT_TYPES = {
        'summary': ['summary', 'overview', 'report'],
        'comparison': ['compare', 'comparison', 'vs', 'versus'],
        'trend': ['trend', 'trends', 'over time', 'history'],
        'detail': ['detailed', 'detail', 'breakdown', 'deep dive']
    }

    # Entity extraction patterns
    ENTITY_PATTERNS = {
        'state_abbr': r'\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b',
        'state_name': r'\b(Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming)\b',
        'zip': r'\bZIP\s+(?:code\s+)?(\d{5})\b|(?:^|\s)(\d{5})(?:\s|$)',
        'campaign_id': r'campaign\s+(?:id\s+)?(\d+)',
        'keyword_quoted': r'keyword\s+["\']([^"\']+)["\']',
        'outcome': r'\b(completed|missed|abandoned|qualified|interested|not interested|unknown)\b',
    }

    # Aggregation type keywords
    AGGREGATION_KEYWORDS = {
        'average': ['average', 'avg', 'mean'],
        'total': ['total', 'sum', 'cumulative', 'all time'],
        'median': ['median', 'middle', '50th percentile'],
        'max': ['longest', 'highest', 'maximum', 'max', 'single longest', 'most', 'top performing'],
        'min': ['shortest', 'lowest', 'minimum', 'min', 'least', 'fewest'],
        'count': ['how many', 'number of', 'count', 'total number'],
    }

    # Comparison operator patterns
    COMPARISON_PATTERNS = {
        'greater': r'(?:more than|longer than|above|over|greater than|exceeds?)\s+(\d+)\s*(minute|min|second|sec|hour)?s?',
        'less': r'(?:less than|shorter than|below|under|fewer than)\s+(\d+)\s*(minute|min|second|sec|hour)?s?',
        'equals': r'(?:equals?|exactly|precisely)\s+(\d+)\s*(minute|min|second|sec|hour)?s?',
        'top_n': r'top\s+(\d+)',
        'limit_n': r'(?:first|limit)\s+(\d+)',
    }

    # Dimension keywords (group by / per)
    DIMENSION_KEYWORDS = {
        'state': ['by state', 'per state', 'for each state', 'grouped by state', 'in each state'],
        'city': ['by city', 'per city', 'for each city', 'grouped by city'],
        'zip_code': ['by zip', 'per zip', 'by ZIP code', 'per ZIP code'],
        'campaign': ['by campaign', 'per campaign', 'for each campaign', 'by campaign id'],
        'keyword': ['by keyword', 'per keyword', 'for each keyword', 'which keyword'],
        'landing_page': ['by landing page', 'per landing page', 'by page', 'which landing page', 'which page'],
        'outcome': ['by outcome', 'per outcome', 'by call outcome', 'breakdown of outcomes'],
        'ad_group': ['by ad group', 'per ad group'],
        'day_of_week': ['by day of week', 'per day of week', 'by day', 'per day', 'daily breakdown', 'which day', 'what day', 'day of the week', 'day-of-week', 'weekday'],
    }

    def __init__(self):
        """Initialize the query parser."""
        logger.info("QueryParser initialized")

    def parse(self, query: str) -> Dict:
        """
        Enhanced parse with entity extraction, aggregation detection, and dimension detection.

        Args:
            query: Natural language query string

        Returns:
            Dictionary with parsed components including:
            - original_query: Original user query
            - facilities: Facility/campaign names
            - date_range: Date range with start/end dates
            - metrics: Metrics requested (calls, conversions, etc.)
            - report_type: Type of report (summary, comparison, etc.)
            - entities: Extracted entities (states, ZIP codes, keywords, etc.)
            - aggregation: Type of aggregation (average, median, max, etc.)
            - dimensions: What to group by (state, campaign, keyword, etc.)
            - comparisons: Comparison operators and values
            - confidence: Confidence level
        """
        query_lower = query.lower()

        result = {
            'original_query': query,
            'facilities': self.extract_facilities(query),
            'accounts': self.extract_accounts(query_lower),
            'date_range': self.extract_date_range(query_lower),
            'metrics': self.extract_metrics(query_lower),
            'report_type': self.extract_report_type(query_lower),
            'entities': self.extract_entities(query, query_lower),
            'aggregation': self.extract_aggregation(query_lower),
            'dimensions': self.extract_dimensions(query_lower),
            'comparisons': self.extract_comparisons(query_lower),
            'confidence': 'high'  # Can be enhanced with ML model
        }

        logger.info(f"Parsed query: {result}")
        return result

    def extract_accounts(self, query: str) -> List[Dict]:
        """
        Extract account references from query.

        Looks for patterns like:
        - "account X"
        - "X account"
        - Known account names from KNOWN_ACCOUNTS

        Returns:
            List of matched accounts with customer_ids
        """
        accounts = []
        query_lower = query.lower()

        # Check for known account names
        for account_key, account_info in self.KNOWN_ACCOUNTS.items():
            if account_key in query_lower:
                # Avoid duplicates
                if account_info['customer_id'] not in [a['customer_id'] for a in accounts]:
                    accounts.append({
                        'customer_id': account_info['customer_id'],
                        'name': account_info['name'],
                        'matched_term': account_key
                    })
                    logger.info(f"Matched account '{account_key}' to customer_id {account_info['customer_id']}")

        return accounts

    def extract_facilities(self, query: str) -> List[str]:
        """
        Extract facility/campaign names from query.

        Common patterns:
        - Proper nouns (capitalized words like "Wellnesshaven")
        - Known campaign name patterns (like "forward recovery", "wellness haven")
        - Multi-word facility names
        """
        facilities = []

        # First, look for capitalized multi-word names (likely facility names)
        # Examples: "Wellnesshaven", "Serenity Lodge", "Recovery Center"
        pattern = r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b'
        matches = re.findall(pattern, query)

        for match in matches:
            # Filter out common words that aren't facility names
            # Expanded list includes common English words that appear capitalized at sentence starts
            exclude_words = [
                # Months
                'October', 'November', 'December', 'January', 'February', 'March',
                'April', 'May', 'June', 'July', 'August', 'September',
                # Days
                'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
                # Commands/Actions
                'Give', 'Show', 'Tell', 'Get', 'Find', 'Display', 'List', 'Create', 'Make',
                'Compare', 'Analyze', 'Report', 'Generate', 'Provide', 'Include', 'Exclude',
                'Need', 'Want', 'Please', 'Help', 'Check', 'Verify', 'Ensure', 'Confirm',
                # Common sentence starters
                'For', 'The', 'This', 'That', 'These', 'Those', 'It', 'If', 'Is', 'Are',
                'Do', 'Does', 'Did', 'Can', 'Could', 'Would', 'Should', 'Will', 'Shall',
                'Also', 'And', 'But', 'Or', 'Not', 'Only', 'Just', 'Even', 'Still',
                'All', 'Any', 'Some', 'No', 'None', 'Each', 'Every', 'Both', 'Either',
                # Reporting words
                'Summary', 'Performance', 'Campaign', 'Metric', 'Data', 'Account',
                'Week', 'Month', 'Year', 'Last', 'Next', 'Past', 'Recent', 'Latest',
                # Question words
                'What', 'How', 'Why', 'When', 'Where', 'Which', 'Who', 'Whose',
                # Instruction words that appear capitalized in numbered lists
                'Distinguish', 'Between', 'Show', 'Report', 'Track', 'Measure',
                'Add', 'Remove', 'Update', 'Delete', 'Set', 'Use', 'Run', 'Start', 'Stop',
                # Database/metrics terms
                'Claims', 'Metrics', 'Clicks', 'Conversions', 'Calls', 'Leads',
                'Impressions', 'Cost', 'Spend', 'Budget', 'Rate', 'Volume',
                # Platform names (not facility names)
                'Google', 'Ads', 'Meta', 'Facebook', 'Instagram', 'Search', 'Display',
            ]

            # Also skip if the match is too short (less than 4 chars) - likely not a facility name
            # Also skip if the match starts with an exclude word (e.g., "Show Google Ads")
            first_word = match.split()[0] if ' ' in match else match
            if match not in exclude_words and first_word not in exclude_words and len(match) >= 4:
                facilities.append(match)

        # Also look for PascalCase campaign names (e.g., ForwardRecovery, WellnessHaven)
        pascal_pattern = r'\b([A-Z][a-z]+[A-Z][a-zA-Z]*)\b'
        pascal_matches = re.findall(pascal_pattern, query)
        for match in pascal_matches:
            if match not in facilities:
                facilities.append(match)

        # Also look for known campaign keywords (case-insensitive)
        # This helps match "forward recovery" even when written lowercase
        # Use lenient patterns to handle common typos (e.g., "reovery" instead of "recovery")
        known_campaign_patterns = [
            r'\b(flag(?:ler|gler|lar))\b',  # Matches "flagler", "flaggler" (typo), "flaglar"
            r'\b(forward\s*(?:recovery|reovery|recover))\b',  # Matches "forward recovery", "forwardrecovery", "forward reovery"
            r'\b(wellness\s*haven)\b',  # Matches "wellness haven" or "wellnesshaven"
            r'\b(serenity\s*lodge)\b',
            r'\b(recovery\s*center)\b',
            r'\b(healing\s*haven)\b',
        ]

        for pattern in known_campaign_patterns:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                # Capitalize the first letter of each word for consistency
                facility_name = match.group(1).title()
                if facility_name not in facilities:
                    facilities.append(facility_name)

        return facilities

    def extract_date_range(self, query: str) -> Dict:
        """
        Extract date range from query.

        Returns:
            Dict with start_date, end_date, and description
        """
        today = datetime.now().date()

        # Try each date pattern
        for pattern, pattern_type in self.DATE_PATTERNS:
            match = re.search(pattern, query, re.IGNORECASE)

            if match:
                if pattern_type == 'all_time':
                    # "all time", "of all time", "ever", etc.
                    # Use a very wide date range to capture all data
                    # Start from 2020 (or adjust based on your data's earliest date)
                    start_date = datetime(2020, 1, 1).date()
                    end_date = today

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': (end_date - start_date).days,
                        'description': "All time"
                    }

                elif pattern_type == 'month_range_repeated':
                    # "nov 3 - nov 7" or "november 3 to november 7" (month name repeated)
                    month_str = match.group(1)
                    start_day = int(match.group(2))
                    end_day = int(match.group(3))

                    # Map month abbreviation to number
                    month_map = {
                        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
                        'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
                        'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
                    }
                    month_num = month_map.get(month_str[:3].lower())

                    # Assume current year unless specified
                    year = today.year

                    start_date = datetime(year, month_num, start_day).date()
                    end_date = datetime(year, month_num, end_day).date()

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': (end_date - start_date).days + 1,  # Include both start and end days
                        'description': f"{month_str.title()} {start_day}-{end_day}, {year}"
                    }

                elif pattern_type == 'month_range':
                    # "oct 17-24" or "october 17-24"
                    month_str = match.group(1)
                    start_day = int(match.group(2))
                    end_day = int(match.group(3))

                    # Map month abbreviation to number
                    month_map = {
                        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
                        'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
                        'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
                    }
                    month_num = month_map.get(month_str[:3].lower())

                    # Assume current year unless specified
                    year = today.year

                    start_date = datetime(year, month_num, start_day).date()
                    end_date = datetime(year, month_num, end_day).date()

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': (end_date - start_date).days + 1,  # Include both start and end days
                        'description': f"{month_str.title()} {start_day}-{end_day}, {year}"
                    }

                elif pattern_type == 'relative_period':
                    # "last week", "this month", etc.
                    period_modifier = match.group(1)  # last/this/past
                    period_type = match.group(2)      # week/month/quarter/year

                    return self._parse_relative_period(period_modifier, period_type, today)

                elif pattern_type == 'last_n_days':
                    # "last 7 days", "past 14 days", "previous 30 days"
                    days = int(match.group(1))
                    end_date = today
                    start_date = today - timedelta(days=days)

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': days,
                        'description': f"Last {days} days"
                    }

                elif pattern_type == 'last_n_weeks':
                    # "last 2 weeks", "past 3 weeks"
                    weeks = int(match.group(1))
                    days = weeks * 7
                    end_date = today
                    start_date = today - timedelta(days=days)

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': days,
                        'description': f"Last {weeks} week{'s' if weeks > 1 else ''}"
                    }

                elif pattern_type == 'iso_range':
                    # "2024-10-17 to 2024-10-24" or "from 2024-10-17 to 2024-10-24"
                    start_date_str = match.group(1)
                    end_date_str = match.group(2)

                    start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                    end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': (end_date - start_date).days,
                        'description': f"{start_date} to {end_date}"
                    }

                elif pattern_type == 'days_ago':
                    # "7 days ago", "30 days ago"
                    days = int(match.group(1))
                    end_date = today
                    start_date = today - timedelta(days=days)

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': days,
                        'description': f"Last {days} days"
                    }

                elif pattern_type == 'simple_date':
                    # "yesterday", "today"
                    date_word = match.group(1)
                    if date_word == 'yesterday':
                        target_date = today - timedelta(days=1)
                    else:
                        target_date = today

                    return {
                        'start_date': target_date,
                        'end_date': target_date,
                        'days': 1,
                        'description': date_word.title()
                    }

                elif pattern_type == 'month_year':
                    # "september 2024"
                    month_str = match.group(1)
                    year = int(match.group(2))

                    month_map = {
                        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
                        'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
                        'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
                    }
                    month_num = month_map.get(month_str[:3].lower())

                    start_date = datetime(year, month_num, 1).date()
                    # Last day of month
                    if month_num == 12:
                        end_date = datetime(year, 12, 31).date()
                    else:
                        end_date = (datetime(year, month_num + 1, 1) - timedelta(days=1)).date()

                    return {
                        'start_date': start_date,
                        'end_date': end_date,
                        'days': (end_date - start_date).days,
                        'description': f"{month_str.title()} {year}"
                    }

        # Default: last 30 days
        return {
            'start_date': today - timedelta(days=30),
            'end_date': today,
            'days': 30,
            'description': "Last 30 days (default)"
        }

    def _parse_relative_period(self, modifier: str, period: str, today: datetime.date) -> Dict:
        """Parse relative periods like 'last week', 'this month'."""

        if period == 'week':
            if modifier in ['last', 'past']:
                # Last week (Monday to Sunday)
                days_since_monday = today.weekday()
                last_monday = today - timedelta(days=days_since_monday + 7)
                last_sunday = last_monday + timedelta(days=6)

                return {
                    'start_date': last_monday,
                    'end_date': last_sunday,
                    'days': 7,
                    'description': f"Last week ({last_monday} to {last_sunday})"
                }
            else:  # this week
                days_since_monday = today.weekday()
                this_monday = today - timedelta(days=days_since_monday)

                return {
                    'start_date': this_monday,
                    'end_date': today,
                    'days': (today - this_monday).days,
                    'description': f"This week ({this_monday} to {today})"
                }

        elif period == 'month':
            if modifier in ['last', 'past']:
                # Last month
                first_of_this_month = today.replace(day=1)
                last_day_of_last_month = first_of_this_month - timedelta(days=1)
                first_of_last_month = last_day_of_last_month.replace(day=1)

                return {
                    'start_date': first_of_last_month,
                    'end_date': last_day_of_last_month,
                    'days': (last_day_of_last_month - first_of_last_month).days,
                    'description': f"Last month ({first_of_last_month.strftime('%B %Y')})"
                }
            else:  # this month
                first_of_month = today.replace(day=1)

                return {
                    'start_date': first_of_month,
                    'end_date': today,
                    'days': (today - first_of_month).days,
                    'description': f"This month ({today.strftime('%B %Y')})"
                }

        # Default fallback
        return {
            'start_date': today - timedelta(days=30),
            'end_date': today,
            'days': 30,
            'description': "Last 30 days"
        }

    def extract_metrics(self, query: str) -> List[str]:
        """Extract requested metrics from query."""
        metrics = []

        for metric_category, keywords in self.METRIC_KEYWORDS.items():
            for keyword in keywords:
                if keyword in query:
                    if metric_category not in metrics:
                        metrics.append(metric_category)
                    break

        # If no specific metrics mentioned, return all
        if not metrics:
            metrics = ['performance']  # Default to general performance

        return metrics

    def extract_report_type(self, query: str) -> str:
        """Determine the type of report requested."""

        for report_type, keywords in self.REPORT_TYPES.items():
            for keyword in keywords:
                if keyword in query:
                    return report_type

        return 'summary'  # Default report type

    def extract_entities(self, query: str, query_lower: str) -> Dict:
        """
        Extract entities like states, ZIP codes, keywords, campaign IDs, outcomes.

        Args:
            query: Original query (preserves case)
            query_lower: Lowercased query

        Returns:
            Dictionary with extracted entities
        """
        entities = {
            'states': [],
            'zip_codes': [],
            'campaign_ids': [],
            'keywords': [],
            'outcomes': [],
        }

        # Extract state abbreviations (e.g., "FL", "CA", "TX")
        # ISS-002 FIX: Context-aware filtering for ambiguous state abbreviations
        # These state abbreviations are also common English words and need special handling
        ambiguous_states = {'ME', 'OR', 'IN', 'HI', 'OK', 'ID', 'PA', 'MA', 'LA', 'AL', 'DE', 'OH'}

        # State-related context patterns that indicate user is actually referring to a state
        state_context_patterns = [
            r'\bfrom\s+', r'\bin\s+', r'\bstate\s+', r'\bcalls?\s+(?:from\s+)?',
            r'\bleads?\s+(?:from\s+)?', r'\blocated\s+in\s+', r'\bby\s+state\b'
        ]

        state_abbr_match = re.findall(self.ENTITY_PATTERNS['state_abbr'], query.upper())
        if state_abbr_match:
            for state in state_abbr_match:
                if state in ambiguous_states:
                    # For ambiguous states, check if:
                    # 1. It was explicitly uppercase in the original query
                    # 2. Or preceded by state-related context
                    state_pattern = r'\b' + state + r'\b'
                    original_match = re.search(state_pattern, query)  # Case-sensitive search

                    if original_match:
                        # Check if it's uppercase in original query
                        if original_match.group() == state:
                            entities['states'].append(state)
                        else:
                            # Check for state-related context before this word
                            before_state = query[:original_match.start()].lower()
                            has_context = any(re.search(pattern + r'$', before_state, re.IGNORECASE)
                                            for pattern in state_context_patterns)
                            if has_context:
                                entities['states'].append(state)
                            # Otherwise, skip this ambiguous state (e.g., "show me" -> don't extract ME)
                else:
                    # Non-ambiguous states are always extracted
                    if state not in entities['states']:
                        entities['states'].append(state)

        # Extract full state names (e.g., "Florida", "California")
        state_name_match = re.findall(self.ENTITY_PATTERNS['state_name'], query, re.IGNORECASE)
        if state_name_match:
            # Convert to abbreviations using state mapping
            state_to_abbr = {
                'alabama': 'AL', 'alaska': 'AK', 'arizona': 'AZ', 'arkansas': 'AR',
                'california': 'CA', 'colorado': 'CO', 'connecticut': 'CT', 'delaware': 'DE',
                'florida': 'FL', 'georgia': 'GA', 'hawaii': 'HI', 'idaho': 'ID',
                'illinois': 'IL', 'indiana': 'IN', 'iowa': 'IA', 'kansas': 'KS',
                'kentucky': 'KY', 'louisiana': 'LA', 'maine': 'ME', 'maryland': 'MD',
                'massachusetts': 'MA', 'michigan': 'MI', 'minnesota': 'MN', 'mississippi': 'MS',
                'missouri': 'MO', 'montana': 'MT', 'nebraska': 'NE', 'nevada': 'NV',
                'new hampshire': 'NH', 'new jersey': 'NJ', 'new mexico': 'NM', 'new york': 'NY',
                'north carolina': 'NC', 'north dakota': 'ND', 'ohio': 'OH', 'oklahoma': 'OK',
                'oregon': 'OR', 'pennsylvania': 'PA', 'rhode island': 'RI', 'south carolina': 'SC',
                'south dakota': 'SD', 'tennessee': 'TN', 'texas': 'TX', 'utah': 'UT',
                'vermont': 'VT', 'virginia': 'VA', 'washington': 'WA', 'west virginia': 'WV',
                'wisconsin': 'WI', 'wyoming': 'WY'
            }
            for state_name in state_name_match:
                abbr = state_to_abbr.get(state_name.lower())
                if abbr and abbr not in entities['states']:
                    entities['states'].append(abbr)

        # Extract ZIP codes
        zip_match = re.findall(self.ENTITY_PATTERNS['zip'], query_lower)
        if zip_match:
            # Flatten tuple results and filter empty strings
            for match in zip_match:
                if isinstance(match, tuple):
                    for zip_code in match:
                        if zip_code and zip_code not in entities['zip_codes']:
                            entities['zip_codes'].append(zip_code)
                elif match and match not in entities['zip_codes']:
                    entities['zip_codes'].append(match)

        # Extract campaign IDs
        campaign_id_match = re.findall(self.ENTITY_PATTERNS['campaign_id'], query_lower)
        if campaign_id_match:
            entities['campaign_ids'] = [int(cid) for cid in campaign_id_match]

        # Extract quoted keywords
        keyword_match = re.findall(self.ENTITY_PATTERNS['keyword_quoted'], query_lower)
        if keyword_match:
            entities['keywords'] = keyword_match

        # Extract call outcomes
        outcome_match = re.findall(self.ENTITY_PATTERNS['outcome'], query_lower)
        if outcome_match:
            entities['outcomes'] = outcome_match

        return entities

    def extract_aggregation(self, query: str) -> str:
        """
        Detect aggregation type from query.

        Returns:
            'average', 'total', 'median', 'max', 'min', or 'count'
        """
        for agg_type, keywords in self.AGGREGATION_KEYWORDS.items():
            for keyword in keywords:
                if keyword in query:
                    return agg_type

        # Default to average for most queries
        return 'average'

    def extract_dimensions(self, query: str) -> List[str]:
        """
        Extract dimensions to group by (state, campaign, keyword, etc.).

        Returns:
            List of dimension names
        """
        dimensions = []

        for dimension, keywords in self.DIMENSION_KEYWORDS.items():
            for keyword in keywords:
                if keyword in query:
                    if dimension not in dimensions:
                        dimensions.append(dimension)
                    break

        return dimensions

    def extract_comparisons(self, query: str) -> Dict:
        """
        Extract comparison operators and values (e.g., "longer than 10 minutes").

        Returns:
            Dictionary with operator, value, and unit
        """
        comparisons = []

        for operator, pattern in self.COMPARISON_PATTERNS.items():
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                value = int(match.group(1))
                unit = match.group(2) if len(match.groups()) > 1 and match.group(2) else None

                # Convert to seconds if needed
                if unit:
                    unit_lower = unit.lower()
                    if 'min' in unit_lower:
                        value_seconds = value * 60
                    elif 'hour' in unit_lower:
                        value_seconds = value * 3600
                    else:  # seconds
                        value_seconds = value
                else:
                    value_seconds = value

                comparisons.append({
                    'operator': operator,
                    'value': value,
                    'value_seconds': value_seconds,
                    'unit': unit or 'seconds'
                })

        return comparisons if comparisons else []
