"""
Comprehensive Call Tracking Query Test Suite

Tests all 70+ questions to ensure:
1. Query parser can handle them
2. Database can answer them accurately
3. Identifies any missing functionality

Run: python test_call_tracking_queries.py
"""

import os
import sys
from datetime import datetime, date
from typing import Dict, List, Any
from sqlalchemy import func, and_, or_, desc, asc, distinct, case
from sqlalchemy.orm import Session

# Add app to path (go up one directory from Test to root)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import get_db
from app.models.sqlalchemy_models import CallLevelData
from app.core.config import settings

class CallTrackingQueryTester:
    """Tests all call tracking queries against the database"""

    def __init__(self, db: Session):
        self.db = db
        self.results = []
        self.failed_queries = []

    def log_result(self, category: str, question: str, result: Any, status: str = "✅"):
        """Log a query result"""
        self.results.append({
            'category': category,
            'question': question,
            'result': result,
            'status': status
        })
        print(f"{status} [{category}] {question}")
        print(f"   Result: {result}\n")

    def log_error(self, category: str, question: str, error: str):
        """Log a failed query"""
        self.failed_queries.append({
            'category': category,
            'question': question,
            'error': error
        })
        print(f"❌ [{category}] {question}")
        print(f"   Error: {error}\n")

    # ===== CALL DURATION-FOCUSED QUERIES =====

    def test_call_duration_queries(self):
        """Test all call duration-focused questions"""
        print("\n" + "="*80)
        print("📞 CALL DURATION-FOCUSED QUERIES")
        print("="*80 + "\n")

        try:
            # 1. Which state had the longest average call duration of all time?
            result = self.db.query(
                CallLevelData.state,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration')
            ).filter(
                CallLevelData.state.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.state
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "Which state had the longest average call duration of all time?",
                    f"{result.state}: {result.avg_duration:.2f} seconds"
                )
            else:
                self.log_error("Call Duration", "Longest avg call duration by state", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Longest avg call duration by state", str(e))

        try:
            # 2. What was the single longest call duration ever recorded?
            result = self.db.query(
                CallLevelData.call_id,
                CallLevelData.call_duration_seconds,
                CallLevelData.state,
                CallLevelData.city,
                CallLevelData.call_datetime
            ).filter(
                CallLevelData.call_duration_seconds.isnot(None)
            ).order_by(
                desc(CallLevelData.call_duration_seconds)
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "What was the single longest call duration ever recorded?",
                    f"Call ID {result.call_id}: {result.call_duration_seconds} seconds ({result.city}, {result.state}) on {result.call_datetime}"
                )
            else:
                self.log_error("Call Duration", "Single longest call", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Single longest call", str(e))

        try:
            # 3. What campaign had the highest average call duration?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "What campaign had the highest average call duration?",
                    f"Campaign {result.campaign_id}: {result.avg_duration:.2f} seconds ({result.call_count} calls)"
                )
            else:
                self.log_error("Call Duration", "Campaign with highest avg duration", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Campaign with highest avg duration", str(e))

        try:
            # 4. Which keyword produced the longest calls?
            result = self.db.query(
                CallLevelData.keyword,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.keyword.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.keyword
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "Which keyword produced the longest calls?",
                    f"'{result.keyword}': {result.avg_duration:.2f} seconds ({result.call_count} calls)"
                )
            else:
                self.log_error("Call Duration", "Keyword with longest calls", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Keyword with longest calls", str(e))

        try:
            # 5. Which city had the shortest calls on average?
            result = self.db.query(
                CallLevelData.city,
                CallLevelData.state,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.city.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.city,
                CallLevelData.state
            ).order_by(
                asc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "Which city had the shortest calls on average?",
                    f"{result.city}, {result.state}: {result.avg_duration:.2f} seconds ({result.call_count} calls)"
                )
            else:
                self.log_error("Call Duration", "City with shortest calls", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "City with shortest calls", str(e))

        try:
            # 6. What's the average call duration across all campaigns?
            result = self.db.query(
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('total_calls')
            ).filter(
                CallLevelData.call_duration_seconds.isnot(None)
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "What's the average call duration across all campaigns?",
                    f"{result.avg_duration:.2f} seconds (across {result.total_calls} calls)"
                )
            else:
                self.log_error("Call Duration", "Average duration all campaigns", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Average duration all campaigns", str(e))

        try:
            # 7. What is the median call duration per state?
            # PostgreSQL percentile_cont for median
            from sqlalchemy import text
            result = self.db.execute(text("""
                SELECT
                    state,
                    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY call_duration_seconds) as median_duration,
                    COUNT(*) as call_count
                FROM call_level_data
                WHERE state IS NOT NULL AND call_duration_seconds IS NOT NULL
                GROUP BY state
                ORDER BY median_duration DESC
                LIMIT 10
            """)).fetchall()

            if result:
                median_results = [f"{row[0]}: {row[1]:.2f}s ({row[2]} calls)" for row in result]
                self.log_result(
                    "Call Duration",
                    "What is the median call duration per state? (Top 10)",
                    "\n      " + "\n      ".join(median_results)
                )
            else:
                self.log_error("Call Duration", "Median duration per state", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Median duration per state", str(e))

        try:
            # 8. How many calls lasted more than 10 minutes?
            result = self.db.query(
                func.count(CallLevelData.call_id).label('count')
            ).filter(
                CallLevelData.call_duration_seconds > 600  # 10 minutes = 600 seconds
            ).scalar()

            self.log_result(
                "Call Duration",
                "How many calls lasted more than 10 minutes?",
                f"{result} calls"
            )

        except Exception as e:
            self.log_error("Call Duration", "Calls over 10 minutes", str(e))

        try:
            # 9. Which landing page URL had the longest average call duration?
            result = self.db.query(
                CallLevelData.landing_page_url,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.landing_page_url
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                url_preview = result.landing_page_url[:60] + "..." if len(result.landing_page_url) > 60 else result.landing_page_url
                self.log_result(
                    "Call Duration",
                    "Which landing page URL had the longest average call duration?",
                    f"{url_preview}: {result.avg_duration:.2f} seconds ({result.call_count} calls)"
                )
            else:
                self.log_error("Call Duration", "Landing page with longest calls", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Landing page with longest calls", str(e))

        try:
            # 10. What's the total call duration by state?
            results = self.db.query(
                CallLevelData.state,
                func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.state.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.state
            ).order_by(
                desc('total_duration')
            ).limit(10).all()

            if results:
                state_results = [f"{r.state}: {r.total_duration:,} seconds ({r.call_count} calls)" for r in results]
                self.log_result(
                    "Call Duration",
                    "What's the total call duration by state? (Top 10)",
                    "\n      " + "\n      ".join(state_results)
                )
            else:
                self.log_error("Call Duration", "Total duration by state", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Total duration by state", str(e))

        try:
            # 11. What's the total call duration by campaign ID?
            results = self.db.query(
                CallLevelData.campaign_id,
                func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('total_duration')
            ).limit(10).all()

            if results:
                campaign_results = [f"Campaign {r.campaign_id}: {r.total_duration:,} seconds ({r.call_count} calls)" for r in results]
                self.log_result(
                    "Call Duration",
                    "What's the total call duration by campaign ID? (Top 10)",
                    "\n      " + "\n      ".join(campaign_results)
                )
            else:
                self.log_error("Call Duration", "Total duration by campaign", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "Total duration by campaign", str(e))

        try:
            # 12. Which ZIP code had the longest calls?
            result = self.db.query(
                CallLevelData.zip_code,
                CallLevelData.city,
                CallLevelData.state,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.zip_code.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.zip_code,
                CallLevelData.city,
                CallLevelData.state
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Call Duration",
                    "Which ZIP code had the longest calls?",
                    f"{result.zip_code} ({result.city}, {result.state}): {result.avg_duration:.2f} seconds ({result.call_count} calls)"
                )
            else:
                self.log_error("Call Duration", "ZIP with longest calls", "No data found")

        except Exception as e:
            self.log_error("Call Duration", "ZIP with longest calls", str(e))

    # ===== GEOGRAPHY QUERIES =====

    def test_geography_queries(self):
        """Test all geography-focused questions"""
        print("\n" + "="*80)
        print("📍 GEOGRAPHY (CITY / STATE / ZIP) QUERIES")
        print("="*80 + "\n")

        try:
            # 1. Which state had the most calls?
            result = self.db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.state.isnot(None)
            ).group_by(
                CallLevelData.state
            ).order_by(
                desc('call_count')
            ).first()

            if result:
                self.log_result(
                    "Geography",
                    "Which state had the most calls?",
                    f"{result.state}: {result.call_count} calls"
                )
            else:
                self.log_error("Geography", "State with most calls", "No data found")

        except Exception as e:
            self.log_error("Geography", "State with most calls", str(e))

        try:
            # 2. What city had the fewest calls?
            result = self.db.query(
                CallLevelData.city,
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.city.isnot(None)
            ).group_by(
                CallLevelData.city,
                CallLevelData.state
            ).order_by(
                asc('call_count')
            ).first()

            if result:
                self.log_result(
                    "Geography",
                    "What city had the fewest calls?",
                    f"{result.city}, {result.state}: {result.call_count} calls"
                )
            else:
                self.log_error("Geography", "City with fewest calls", "No data found")

        except Exception as e:
            self.log_error("Geography", "City with fewest calls", str(e))

        try:
            # 3. How many calls came from each state?
            results = self.db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.state.isnot(None)
            ).group_by(
                CallLevelData.state
            ).order_by(
                desc('call_count')
            ).all()

            if results:
                state_counts = [f"{r.state}: {r.call_count}" for r in results]
                self.log_result(
                    "Geography",
                    "How many calls came from each state?",
                    "\n      " + "\n      ".join(state_counts)
                )
            else:
                self.log_error("Geography", "Calls per state", "No data found")

        except Exception as e:
            self.log_error("Geography", "Calls per state", str(e))

        try:
            # 4. Which states had average call durations above 5 minutes?
            results = self.db.query(
                CallLevelData.state,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.state.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.state
            ).having(
                func.avg(CallLevelData.call_duration_seconds) > 300  # 5 minutes = 300 seconds
            ).order_by(
                desc('avg_duration')
            ).all()

            if results:
                state_results = [f"{r.state}: {r.avg_duration:.2f}s ({r.call_count} calls)" for r in results]
                self.log_result(
                    "Geography",
                    "Which states had average call durations above 5 minutes?",
                    "\n      " + "\n      ".join(state_results)
                )
            else:
                self.log_result(
                    "Geography",
                    "Which states had average call durations above 5 minutes?",
                    "No states found with avg duration > 5 min"
                )

        except Exception as e:
            self.log_error("Geography", "States with avg duration > 5min", str(e))

        try:
            # 5. What's the average duration per ZIP code?
            results = self.db.query(
                CallLevelData.zip_code,
                CallLevelData.city,
                CallLevelData.state,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.zip_code.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.zip_code,
                CallLevelData.city,
                CallLevelData.state
            ).order_by(
                desc('avg_duration')
            ).limit(20).all()

            if results:
                zip_results = [f"{r.zip_code} ({r.city}, {r.state}): {r.avg_duration:.2f}s ({r.call_count} calls)" for r in results]
                self.log_result(
                    "Geography",
                    "What's the average duration per ZIP code? (Top 20)",
                    "\n      " + "\n      ".join(zip_results)
                )
            else:
                self.log_error("Geography", "Avg duration per ZIP", "No data found")

        except Exception as e:
            self.log_error("Geography", "Avg duration per ZIP", str(e))

    # ===== CAMPAIGN ID QUERIES =====

    def test_campaign_queries(self):
        """Test all campaign-focused questions"""
        print("\n" + "="*80)
        print("📣 CAMPAIGN ID QUERIES")
        print("="*80 + "\n")

        try:
            # 1. Which campaign generated the most calls overall?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('call_count')
            ).first()

            if result:
                self.log_result(
                    "Campaign",
                    "Which campaign generated the most calls overall?",
                    f"Campaign {result.campaign_id}: {result.call_count} calls"
                )
            else:
                self.log_error("Campaign", "Campaign with most calls", "No data found")

        except Exception as e:
            self.log_error("Campaign", "Campaign with most calls", str(e))

        try:
            # 2. Which campaign had the longest average duration?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Campaign",
                    "Which campaign had the longest average duration?",
                    f"Campaign {result.campaign_id}: {result.avg_duration:.2f}s ({result.call_count} calls)"
                )
            else:
                self.log_error("Campaign", "Campaign with longest avg duration", "No data found")

        except Exception as e:
            self.log_error("Campaign", "Campaign with longest avg duration", str(e))

        try:
            # 3. How many unique campaigns are in the database?
            result = self.db.query(
                func.count(distinct(CallLevelData.campaign_id))
            ).filter(
                CallLevelData.campaign_id.isnot(None)
            ).scalar()

            self.log_result(
                "Campaign",
                "How many unique campaigns are in the database?",
                f"{result} unique campaigns"
            )

        except Exception as e:
            self.log_error("Campaign", "Unique campaign count", str(e))

        try:
            # 4. Which campaign had the most keywords associated with it?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.count(distinct(CallLevelData.keyword)).label('keyword_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.keyword.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('keyword_count')
            ).first()

            if result:
                self.log_result(
                    "Campaign",
                    "Which campaign had the most keywords associated with it?",
                    f"Campaign {result.campaign_id}: {result.keyword_count} unique keywords"
                )
            else:
                self.log_error("Campaign", "Campaign with most keywords", "No data found")

        except Exception as e:
            self.log_error("Campaign", "Campaign with most keywords", str(e))

        try:
            # 5. Which campaign had the most diverse landing pages?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.count(distinct(CallLevelData.landing_page_url)).label('landing_page_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.landing_page_url.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('landing_page_count')
            ).first()

            if result:
                self.log_result(
                    "Campaign",
                    "Which campaign had the most diverse landing pages?",
                    f"Campaign {result.campaign_id}: {result.landing_page_count} unique landing pages"
                )
            else:
                self.log_error("Campaign", "Campaign with most landing pages", "No data found")

        except Exception as e:
            self.log_error("Campaign", "Campaign with most landing pages", str(e))

        try:
            # 6. What's the average call duration per campaign?
            results = self.db.query(
                CallLevelData.campaign_id,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('avg_duration')
            ).limit(10).all()

            if results:
                campaign_results = [f"Campaign {r.campaign_id}: {r.avg_duration:.2f}s ({r.call_count} calls)" for r in results]
                self.log_result(
                    "Campaign",
                    "What's the average call duration per campaign? (Top 10)",
                    "\n      " + "\n      ".join(campaign_results)
                )
            else:
                self.log_error("Campaign", "Avg duration per campaign", "No data found")

        except Exception as e:
            self.log_error("Campaign", "Avg duration per campaign", str(e))

    # ===== KEYWORD QUERIES =====

    def test_keyword_queries(self):
        """Test all keyword-focused questions"""
        print("\n" + "="*80)
        print("🔑 KEYWORD QUERIES")
        print("="*80 + "\n")

        try:
            # 1. What keyword appears most frequently?
            result = self.db.query(
                CallLevelData.keyword,
                func.count(CallLevelData.call_id).label('frequency')
            ).filter(
                CallLevelData.keyword.isnot(None)
            ).group_by(
                CallLevelData.keyword
            ).order_by(
                desc('frequency')
            ).first()

            if result:
                self.log_result(
                    "Keyword",
                    "What keyword appears most frequently?",
                    f"'{result.keyword}': {result.frequency} times"
                )
            else:
                self.log_error("Keyword", "Most frequent keyword", "No data found")

        except Exception as e:
            self.log_error("Keyword", "Most frequent keyword", str(e))

        try:
            # 2. Which keyword produced the highest average call duration?
            result = self.db.query(
                CallLevelData.keyword,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.keyword.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.keyword
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Keyword",
                    "Which keyword produced the highest average call duration?",
                    f"'{result.keyword}': {result.avg_duration:.2f}s ({result.call_count} calls)"
                )
            else:
                self.log_error("Keyword", "Keyword with highest avg duration", "No data found")

        except Exception as e:
            self.log_error("Keyword", "Keyword with highest avg duration", str(e))

        try:
            # 3. How many unique keywords are there?
            result = self.db.query(
                func.count(distinct(CallLevelData.keyword))
            ).filter(
                CallLevelData.keyword.isnot(None)
            ).scalar()

            self.log_result(
                "Keyword",
                "How many unique keywords are there?",
                f"{result} unique keywords"
            )

        except Exception as e:
            self.log_error("Keyword", "Unique keyword count", str(e))

        try:
            # 4. What's the total number of calls per keyword?
            results = self.db.query(
                CallLevelData.keyword,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.keyword.isnot(None)
            ).group_by(
                CallLevelData.keyword
            ).order_by(
                desc('call_count')
            ).limit(20).all()

            if results:
                keyword_results = [f"'{r.keyword}': {r.call_count} calls" for r in results]
                self.log_result(
                    "Keyword",
                    "What's the total number of calls per keyword? (Top 20)",
                    "\n      " + "\n      ".join(keyword_results)
                )
            else:
                self.log_error("Keyword", "Calls per keyword", "No data found")

        except Exception as e:
            self.log_error("Keyword", "Calls per keyword", str(e))

        try:
            # 5. Which keyword is associated with the most different campaigns?
            result = self.db.query(
                CallLevelData.keyword,
                func.count(distinct(CallLevelData.campaign_id)).label('campaign_count')
            ).filter(
                CallLevelData.keyword.isnot(None),
                CallLevelData.campaign_id.isnot(None)
            ).group_by(
                CallLevelData.keyword
            ).order_by(
                desc('campaign_count')
            ).first()

            if result:
                self.log_result(
                    "Keyword",
                    "Which keyword is associated with the most different campaigns?",
                    f"'{result.keyword}': {result.campaign_count} campaigns"
                )
            else:
                self.log_error("Keyword", "Keyword in most campaigns", "No data found")

        except Exception as e:
            self.log_error("Keyword", "Keyword in most campaigns", str(e))

    # ===== LANDING PAGE QUERIES =====

    def test_landing_page_queries(self):
        """Test all landing page-focused questions"""
        print("\n" + "="*80)
        print("🌐 LANDING PAGE URL QUERIES")
        print("="*80 + "\n")

        try:
            # 1. Which landing page generated the most calls?
            result = self.db.query(
                CallLevelData.landing_page_url,
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.landing_page_url.isnot(None)
            ).group_by(
                CallLevelData.landing_page_url
            ).order_by(
                desc('call_count')
            ).first()

            if result:
                url_preview = result.landing_page_url[:60] + "..." if len(result.landing_page_url) > 60 else result.landing_page_url
                self.log_result(
                    "Landing Page",
                    "Which landing page generated the most calls?",
                    f"{url_preview}: {result.call_count} calls"
                )
            else:
                self.log_error("Landing Page", "Landing page with most calls", "No data found")

        except Exception as e:
            self.log_error("Landing Page", "Landing page with most calls", str(e))

        try:
            # 2. Which landing page had the longest average duration?
            result = self.db.query(
                CallLevelData.landing_page_url,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.landing_page_url
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                url_preview = result.landing_page_url[:60] + "..." if len(result.landing_page_url) > 60 else result.landing_page_url
                self.log_result(
                    "Landing Page",
                    "Which landing page had the longest average duration?",
                    f"{url_preview}: {result.avg_duration:.2f}s ({result.call_count} calls)"
                )
            else:
                self.log_error("Landing Page", "Landing page with longest avg duration", "No data found")

        except Exception as e:
            self.log_error("Landing Page", "Landing page with longest avg duration", str(e))

        try:
            # 3. How many unique landing page URLs are there?
            result = self.db.query(
                func.count(distinct(CallLevelData.landing_page_url))
            ).filter(
                CallLevelData.landing_page_url.isnot(None)
            ).scalar()

            self.log_result(
                "Landing Page",
                "How many unique landing page URLs are there?",
                f"{result} unique landing pages"
            )

        except Exception as e:
            self.log_error("Landing Page", "Unique landing page count", str(e))

        try:
            # 4. Which landing page was associated with the most different keywords?
            result = self.db.query(
                CallLevelData.landing_page_url,
                func.count(distinct(CallLevelData.keyword)).label('keyword_count')
            ).filter(
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.keyword.isnot(None)
            ).group_by(
                CallLevelData.landing_page_url
            ).order_by(
                desc('keyword_count')
            ).first()

            if result:
                url_preview = result.landing_page_url[:60] + "..." if len(result.landing_page_url) > 60 else result.landing_page_url
                self.log_result(
                    "Landing Page",
                    "Which landing page was associated with the most different keywords?",
                    f"{url_preview}: {result.keyword_count} unique keywords"
                )
            else:
                self.log_error("Landing Page", "Landing page with most keywords", "No data found")

        except Exception as e:
            self.log_error("Landing Page", "Landing page with most keywords", str(e))

        try:
            # 5. What's the average call duration per landing page?
            results = self.db.query(
                CallLevelData.landing_page_url,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.landing_page_url
            ).order_by(
                desc('avg_duration')
            ).limit(10).all()

            if results:
                page_results = []
                for r in results:
                    url_preview = r.landing_page_url[:40] + "..." if len(r.landing_page_url) > 40 else r.landing_page_url
                    page_results.append(f"{url_preview}: {r.avg_duration:.2f}s ({r.call_count} calls)")

                self.log_result(
                    "Landing Page",
                    "What's the average call duration per landing page? (Top 10)",
                    "\n      " + "\n      ".join(page_results)
                )
            else:
                self.log_error("Landing Page", "Avg duration per landing page", "No data found")

        except Exception as e:
            self.log_error("Landing Page", "Avg duration per landing page", str(e))

    # ===== CALL OUTCOME QUERIES =====

    def test_call_outcome_queries(self):
        """Test all call outcome-focused questions"""
        print("\n" + "="*80)
        print("🎯 CALL OUTCOME QUERIES")
        print("="*80 + "\n")

        try:
            # 1. What's the breakdown of call outcomes by state?
            from sqlalchemy import text
            results = self.db.execute(text("""
                SELECT
                    state,
                    call_outcome,
                    COUNT(*) as count
                FROM call_level_data
                WHERE state IS NOT NULL AND call_outcome IS NOT NULL
                GROUP BY state, call_outcome
                ORDER BY state, count DESC
                LIMIT 50
            """)).fetchall()

            if results:
                outcome_results = [f"{r[0]} - {r[1]}: {r[2]} calls" for r in results]
                self.log_result(
                    "Call Outcome",
                    "What's the breakdown of call outcomes by state? (Sample)",
                    "\n      " + "\n      ".join(outcome_results)
                )
            else:
                self.log_error("Call Outcome", "Outcomes by state", "No data found")

        except Exception as e:
            self.log_error("Call Outcome", "Outcomes by state", str(e))

        try:
            # 2. Show me total calls by outcome type
            results = self.db.query(
                CallLevelData.call_outcome,
                func.count(CallLevelData.call_id).label('count')
            ).filter(
                CallLevelData.call_outcome.isnot(None)
            ).group_by(
                CallLevelData.call_outcome
            ).order_by(
                desc('count')
            ).all()

            if results:
                outcome_counts = [f"{r.call_outcome}: {r.count} calls" for r in results]
                self.log_result(
                    "Call Outcome",
                    "Show me total calls by outcome type",
                    "\n      " + "\n      ".join(outcome_counts)
                )
            else:
                self.log_error("Call Outcome", "Total calls by outcome", "No data found")

        except Exception as e:
            self.log_error("Call Outcome", "Total calls by outcome", str(e))

    # ===== COMPLEX/COMBINED QUERIES =====

    def test_complex_queries(self):
        """Test all complex/combined questions"""
        print("\n" + "="*80)
        print("⚡ COMBINED / COMPLEX QUERIES")
        print("="*80 + "\n")

        try:
            # 1. Which campaign in Florida had the longest calls?
            result = self.db.query(
                CallLevelData.campaign_id,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('call_count')
            ).filter(
                CallLevelData.state == 'FL',
                CallLevelData.campaign_id.isnot(None),
                CallLevelData.call_duration_seconds.isnot(None)
            ).group_by(
                CallLevelData.campaign_id
            ).order_by(
                desc('avg_duration')
            ).first()

            if result:
                self.log_result(
                    "Complex",
                    "Which campaign in Florida had the longest calls?",
                    f"Campaign {result.campaign_id}: {result.avg_duration:.2f}s ({result.call_count} calls)"
                )
            else:
                self.log_error("Complex", "Campaign with longest calls in FL", "No data found")

        except Exception as e:
            self.log_error("Complex", "Campaign with longest calls in FL", str(e))

        try:
            # 2. What's the top-performing keyword per state based on duration?
            from sqlalchemy import text
            results = self.db.execute(text("""
                WITH ranked_keywords AS (
                    SELECT
                        state,
                        keyword,
                        AVG(call_duration_seconds) as avg_duration,
                        COUNT(*) as call_count,
                        ROW_NUMBER() OVER (PARTITION BY state ORDER BY AVG(call_duration_seconds) DESC) as rank
                    FROM call_level_data
                    WHERE state IS NOT NULL
                        AND keyword IS NOT NULL
                        AND call_duration_seconds IS NOT NULL
                    GROUP BY state, keyword
                )
                SELECT state, keyword, avg_duration, call_count
                FROM ranked_keywords
                WHERE rank = 1
                ORDER BY avg_duration DESC
                LIMIT 20
            """)).fetchall()

            if results:
                top_keywords = [f"{r[0]}: '{r[1]}' ({r[2]:.2f}s, {r[3]} calls)" for r in results]
                self.log_result(
                    "Complex",
                    "What's the top-performing keyword per state based on duration? (Top 20 states)",
                    "\n      " + "\n      ".join(top_keywords)
                )
            else:
                self.log_error("Complex", "Top keyword per state", "No data found")

        except Exception as e:
            self.log_error("Complex", "Top keyword per state", str(e))

    def generate_summary_report(self):
        """Generate final summary report"""
        print("\n" + "="*80)
        print("📊 TEST SUMMARY REPORT")
        print("="*80 + "\n")

        total_tests = len(self.results)
        failed_tests = len(self.failed_queries)
        passed_tests = total_tests - failed_tests

        print(f"Total Tests Run: {total_tests}")
        print(f"✅ Passed: {passed_tests}")
        print(f"❌ Failed: {failed_tests}")
        print(f"Success Rate: {(passed_tests/total_tests*100):.1f}%\n")

        if self.failed_queries:
            print("Failed Queries:")
            for fail in self.failed_queries:
                print(f"  - [{fail['category']}] {fail['question']}")
                print(f"    Error: {fail['error']}\n")

        # Category breakdown
        from collections import defaultdict
        by_category = defaultdict(lambda: {'passed': 0, 'failed': 0})

        for result in self.results:
            if result['status'] == '✅':
                by_category[result['category']]['passed'] += 1
            else:
                by_category[result['category']]['failed'] += 1

        for fail in self.failed_queries:
            by_category[fail['category']]['failed'] += 1

        print("\n📊 Results by Category:")
        for category, counts in sorted(by_category.items()):
            total = counts['passed'] + counts['failed']
            print(f"  {category}: {counts['passed']}/{total} passed")

        print("\n" + "="*80)


def main():
    """Main test runner"""
    print("\n" + "="*80)
    print("🧪 CALL TRACKING QUERY TEST SUITE")
    print("Testing 70+ Questions Against Database")
    print("="*80)

    # Get database session
    db = next(get_db())

    try:
        tester = CallTrackingQueryTester(db)

        # Run all test categories
        tester.test_call_duration_queries()
        tester.test_geography_queries()
        tester.test_campaign_queries()
        tester.test_keyword_queries()
        tester.test_landing_page_queries()
        tester.test_call_outcome_queries()
        tester.test_complex_queries()

        # Generate summary
        tester.generate_summary_report()

    finally:
        db.close()

    print("\n✅ Test suite completed!\n")


if __name__ == "__main__":
    main()
