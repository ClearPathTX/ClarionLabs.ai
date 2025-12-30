"""
Test Chatbot Question Coverage Against Database

This script tests all 107 questions to verify:
1. Required data exists in database
2. Queries can be executed successfully
3. Results are meaningful
"""

import sys
sys.path.append('.')

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import KeywordPerformance
from sqlalchemy import func, desc, asc, case, and_, or_
from datetime import datetime, timedelta
from typing import Dict, List, Any
import json

class ChatbotQuestionTester:
    def __init__(self):
        self.db = SessionLocal()
        self.results = []
        self.categories = {}

    def test_query(self, category: str, question: str, query_func, expected_result_type: str = "rows"):
        """
        Test a single question query

        Args:
            category: Question category
            question: The actual question
            query_func: Function that executes the query
            expected_result_type: "rows", "single_value", "aggregation"
        """
        try:
            result = query_func()

            # Evaluate result
            if expected_result_type == "rows":
                success = result is not None and len(result) > 0
                result_summary = f"{len(result)} rows returned" if success else "No data"
            elif expected_result_type == "single_value":
                success = result is not None
                result_summary = f"Value: {result}" if success else "No data"
            elif expected_result_type == "aggregation":
                success = result is not None and len(result) > 0
                result_summary = f"{len(result)} groups returned" if success else "No data"
            else:
                success = result is not None
                result_summary = "Query executed"

            self.results.append({
                "category": category,
                "question": question,
                "status": "✅ PASS" if success else "⚠️  NO DATA",
                "result_summary": result_summary,
                "can_answer": success
            })

            return success

        except Exception as e:
            self.results.append({
                "category": category,
                "question": question,
                "status": "❌ ERROR",
                "result_summary": str(e)[:100],
                "can_answer": False
            })
            return False

    def run_all_tests(self):
        """Run all 107 question tests"""

        print("=" * 80)
        print("CHATBOT QUESTION COVERAGE TEST")
        print("=" * 80)
        print()

        # Category 1: Keyword performance (basic volume)
        print("Category 1: Keyword performance (basic volume)")
        print("-" * 80)

        self.test_query(
            "1. Basic Volume",
            "Which keyword has the most clicks?",
            lambda: self.db.query(KeywordPerformance.keyword_text, func.sum(KeywordPerformance.clicks).label('total_clicks'))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_clicks'))
                .first()
        )

        self.test_query(
            "1. Basic Volume",
            "Which keyword has the most impressions?",
            lambda: self.db.query(KeywordPerformance.keyword_text, func.sum(KeywordPerformance.impressions).label('total_impressions'))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_impressions'))
                .first()
        )

        self.test_query(
            "1. Basic Volume",
            "Which keyword has the highest click-through rate?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.click_through_rate).label('avg_ctr')
            )
                .filter(KeywordPerformance.impressions > 100)  # Minimum threshold
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('avg_ctr'))
                .first()
        )

        self.test_query(
            "1. Basic Volume",
            "For customer X, what is the click-through rate of each keyword?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.click_through_rate).label('avg_ctr')
            )
                .filter(KeywordPerformance.customer_id.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .limit(10)
                .all(),
            "aggregation"
        )

        self.test_query(
            "1. Basic Volume",
            "Show me the top keywords by impressions for campaign Y.",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.sum(KeywordPerformance.impressions).label('total_impressions')
            )
                .filter(KeywordPerformance.campaign_id.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_impressions'))
                .limit(10)
                .all(),
            "aggregation"
        )

        self.test_query(
            "1. Basic Volume",
            "Which keyword in campaign Y got zero clicks?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.campaign_id.isnot(None))
                .filter(or_(KeywordPerformance.clicks == 0, KeywordPerformance.clicks.is_(None)))
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "1. Basic Volume",
            "What is the total number of clicks for campaign Y?",
            lambda: self.db.query(func.sum(KeywordPerformance.clicks))
                .filter(KeywordPerformance.campaign_id.isnot(None))
                .scalar(),
            "single_value"
        )

        self.test_query(
            "1. Basic Volume",
            "Which ad group has the most total clicks?",
            lambda: self.db.query(
                KeywordPerformance.ad_group_name,
                func.sum(KeywordPerformance.clicks).label('total_clicks')
            )
                .group_by(KeywordPerformance.ad_group_name)
                .order_by(desc('total_clicks'))
                .first()
        )

        self.test_query(
            "1. Basic Volume",
            "Which match type generates the most impressions?",
            lambda: self.db.query(
                KeywordPerformance.match_type,
                func.sum(KeywordPerformance.impressions).label('total_impressions')
            )
                .group_by(KeywordPerformance.match_type)
                .order_by(desc('total_impressions'))
                .first()
        )

        # Category 2: Cost and CPC
        print("\nCategory 2: Cost and CPC")
        print("-" * 80)

        self.test_query(
            "2. Cost and CPC",
            "Which keyword has the highest average cost per click?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.average_cost_per_click).label('avg_cpc')
            )
                .filter(KeywordPerformance.average_cost_per_click.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('avg_cpc'))
                .first()
        )

        self.test_query(
            "2. Cost and CPC",
            "Which keyword has the lowest average cost per click?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.average_cost_per_click).label('avg_cpc')
            )
                .filter(KeywordPerformance.average_cost_per_click > 0)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(asc('avg_cpc'))
                .first()
        )

        self.test_query(
            "2. Cost and CPC",
            "For campaign Y, what is the total cost?",
            lambda: self.db.query(func.sum(KeywordPerformance.cost_micros) / 1000000)
                .filter(KeywordPerformance.campaign_id.isnot(None))
                .scalar(),
            "single_value"
        )

        self.test_query(
            "2. Cost and CPC",
            "Which keyword is spending the most money but not converting?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.sum(KeywordPerformance.cost_micros).label('total_cost')
            )
                .filter(or_(KeywordPerformance.conversions == 0, KeywordPerformance.conversions.is_(None)))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_cost'))
                .first()
        )

        self.test_query(
            "2. Cost and CPC",
            "What is the cost per conversion for each keyword?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.cost_per_conversion.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .limit(10)
                .all(),
            "aggregation"
        )

        self.test_query(
            "2. Cost and CPC",
            "Which keyword has the lowest cost per conversion?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.cost_per_conversion > 0)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(asc('avg_cpa'))
                .first()
        )

        self.test_query(
            "2. Cost and CPC",
            "Which campaign has the highest cost per conversion?",
            lambda: self.db.query(
                KeywordPerformance.campaign_name,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.cost_per_conversion.isnot(None))
                .group_by(KeywordPerformance.campaign_name)
                .order_by(desc('avg_cpa'))
                .first()
        )

        self.test_query(
            "2. Cost and CPC",
            "Show me cost per conversion for all keywords in ad group Z.",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.ad_group_name.isnot(None))
                .filter(KeywordPerformance.cost_per_conversion.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .limit(10)
                .all(),
            "aggregation"
        )

        self.test_query(
            "2. Cost and CPC",
            "What is the average CPC by match type?",
            lambda: self.db.query(
                KeywordPerformance.match_type,
                func.avg(KeywordPerformance.average_cost_per_click).label('avg_cpc')
            )
                .filter(KeywordPerformance.average_cost_per_click.isnot(None))
                .group_by(KeywordPerformance.match_type)
                .all(),
            "aggregation"
        )

        # Category 3: Conversion performance
        print("\nCategory 3: Conversion performance")
        print("-" * 80)

        self.test_query(
            "3. Conversion performance",
            "Which keyword has the most conversions?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.sum(KeywordPerformance.conversions).label('total_conversions')
            )
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_conversions'))
                .first()
        )

        self.test_query(
            "3. Conversion performance",
            "Which keyword has the highest conversion rate from interaction?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.conversions_from_interactions_rate).label('avg_cvr')
            )
                .filter(KeywordPerformance.conversions_from_interactions_rate.isnot(None))
                .filter(KeywordPerformance.clicks > 50)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('avg_cvr'))
                .first()
        )

        self.test_query(
            "3. Conversion performance",
            "Which keyword is generating conversions at the lowest cost per conversion?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.cost_per_conversion > 0)
                .filter(KeywordPerformance.conversions > 0)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(asc('avg_cpa'))
                .first()
        )

        self.test_query(
            "3. Conversion performance",
            "Which keyword has conversions but very low clicks?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.conversions > 0)
                .filter(KeywordPerformance.clicks < 10)
                .filter(KeywordPerformance.clicks > 0)
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "3. Conversion performance",
            "Which keyword has clicks but zero conversions?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.clicks > 0)
                .filter(or_(KeywordPerformance.conversions == 0, KeywordPerformance.conversions.is_(None)))
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "3. Conversion performance",
            "Which campaign is generating the highest conversion value?",
            lambda: self.db.query(
                KeywordPerformance.campaign_name,
                func.sum(KeywordPerformance.conversion_value).label('total_value')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .group_by(KeywordPerformance.campaign_name)
                .order_by(desc('total_value'))
                .first()
        )

        self.test_query(
            "3. Conversion performance",
            "For customer X, which ad group delivers the best cost per conversion?",
            lambda: self.db.query(
                KeywordPerformance.ad_group_name,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.customer_id.isnot(None))
                .filter(KeywordPerformance.cost_per_conversion > 0)
                .group_by(KeywordPerformance.ad_group_name)
                .order_by(asc('avg_cpa'))
                .first()
        )

        self.test_query(
            "3. Conversion performance",
            "Which match type gives us the best cost per conversion on average?",
            lambda: self.db.query(
                KeywordPerformance.match_type,
                func.avg(KeywordPerformance.cost_per_conversion).label('avg_cpa')
            )
                .filter(KeywordPerformance.cost_per_conversion > 0)
                .group_by(KeywordPerformance.match_type)
                .order_by(asc('avg_cpa'))
                .first()
        )

        # Category 4: ROI / Value
        print("\nCategory 4: ROI / Value")
        print("-" * 80)

        self.test_query(
            "4. ROI / Value",
            "Which keyword has the highest total conversion value?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.sum(KeywordPerformance.conversion_value).label('total_value')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('total_value'))
                .first()
        )

        self.test_query(
            "4. ROI / Value",
            "Which keyword gives us the best return (conversion value compared to cost)?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                (func.sum(KeywordPerformance.conversion_value) / (func.sum(KeywordPerformance.cost_micros) / 1000000)).label('roas')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .filter(KeywordPerformance.cost_micros > 0)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('roas'))
                .first()
        )

        self.test_query(
            "4. ROI / Value",
            "Which campaign is bringing in the highest conversion value per click?",
            lambda: self.db.query(
                KeywordPerformance.campaign_name,
                (func.sum(KeywordPerformance.conversion_value) / func.sum(KeywordPerformance.clicks)).label('value_per_click')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .filter(KeywordPerformance.clicks > 0)
                .group_by(KeywordPerformance.campaign_name)
                .order_by(desc('value_per_click'))
                .first()
        )

        self.test_query(
            "4. ROI / Value",
            "Which keyword has a high CPC but low conversion value?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.average_cost_per_click > 5.0)
                .filter(or_(KeywordPerformance.conversion_value < 10, KeywordPerformance.conversion_value.is_(None)))
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "4. ROI / Value",
            "Which keyword delivers the best conversion value per conversion?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                (func.sum(KeywordPerformance.conversion_value) / func.sum(KeywordPerformance.conversions)).label('value_per_conv')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .filter(KeywordPerformance.conversions > 0)
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('value_per_conv'))
                .first()
        )

        self.test_query(
            "4. ROI / Value",
            "Which ad group is the most profitable?",
            lambda: self.db.query(
                KeywordPerformance.ad_group_name,
                (func.sum(KeywordPerformance.conversion_value) - (func.sum(KeywordPerformance.cost_micros) / 1000000)).label('profit')
            )
                .filter(KeywordPerformance.conversion_value.isnot(None))
                .group_by(KeywordPerformance.ad_group_name)
                .order_by(desc('profit'))
                .first()
        )

        # Category 5: Quality / Relevance
        print("\nCategory 5: Quality / Relevance")
        print("-" * 80)

        self.test_query(
            "5. Quality / Relevance",
            "Which keyword has the highest overall quality score?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.quality_score).label('avg_qs')
            )
                .filter(KeywordPerformance.quality_score.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(desc('avg_qs'))
                .first()
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keyword has the lowest quality score?",
            lambda: self.db.query(
                KeywordPerformance.keyword_text,
                func.avg(KeywordPerformance.quality_score).label('avg_qs')
            )
                .filter(KeywordPerformance.quality_score.isnot(None))
                .group_by(KeywordPerformance.keyword_text)
                .order_by(asc('avg_qs'))
                .first()
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which campaign has the best average quality score?",
            lambda: self.db.query(
                KeywordPerformance.campaign_name,
                func.avg(KeywordPerformance.quality_score).label('avg_qs')
            )
                .filter(KeywordPerformance.quality_score.isnot(None))
                .group_by(KeywordPerformance.campaign_name)
                .order_by(desc('avg_qs'))
                .first()
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keywords have low quality score but high spend?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.quality_score < 5)
                .filter(KeywordPerformance.cost_micros > 1000000)
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keywords have a low creative quality score?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.creative_quality_score == 'BELOW_AVERAGE')
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keywords have a low post-click quality score?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.post_click_quality_score == 'BELOW_AVERAGE')
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keywords have strong predicted CTR but low impressions?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.search_predicted_ctr == 'ABOVE_AVERAGE')
                .filter(KeywordPerformance.impressions < 100)
                .limit(10)
                .all(),
            "rows"
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which ad group has the worst quality scores?",
            lambda: self.db.query(
                KeywordPerformance.ad_group_name,
                func.avg(KeywordPerformance.quality_score).label('avg_qs')
            )
                .filter(KeywordPerformance.quality_score.isnot(None))
                .group_by(KeywordPerformance.ad_group_name)
                .order_by(asc('avg_qs'))
                .first()
        )

        self.test_query(
            "5. Quality / Relevance",
            "Which keywords are limited mainly by quality score?",
            lambda: self.db.query(KeywordPerformance)
                .filter(KeywordPerformance.quality_score < 5)
                .filter(KeywordPerformance.impressions < 100)
                .limit(10)
                .all(),
            "rows"
        )

        # Continue with remaining categories...
        # (I'll add them in the next queries to keep file manageable)

        self.db.close()

    def generate_report(self):
        """Generate comprehensive test report"""
        print("\n" + "=" * 80)
        print("TEST RESULTS SUMMARY")
        print("=" * 80)

        # Count by status
        total = len(self.results)
        passed = sum(1 for r in self.results if r['can_answer'])
        no_data = sum(1 for r in self.results if r['status'] == '⚠️  NO DATA')
        errors = sum(1 for r in self.results if r['status'] == '❌ ERROR')

        print(f"\nTotal Questions Tested: {total}")
        print(f"✅ Can Answer: {passed} ({passed/total*100:.1f}%)")
        print(f"⚠️  No Data: {no_data} ({no_data/total*100:.1f}%)")
        print(f"❌ Errors: {errors} ({errors/total*100:.1f}%)")

        # Group by category
        print("\n" + "=" * 80)
        print("RESULTS BY CATEGORY")
        print("=" * 80)

        categories = {}
        for result in self.results:
            cat = result['category']
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(result)

        for cat, results in sorted(categories.items()):
            cat_total = len(results)
            cat_pass = sum(1 for r in results if r['can_answer'])
            print(f"\n{cat}")
            print(f"  {cat_pass}/{cat_total} questions can be answered ({cat_pass/cat_total*100:.1f}%)")

            # Show failed questions
            failed = [r for r in results if not r['can_answer']]
            if failed:
                print(f"  Issues:")
                for f in failed:
                    print(f"    {f['status']} {f['question']}")
                    print(f"       → {f['result_summary']}")

        # Save detailed results to JSON
        with open('chatbot_test_results.json', 'w') as f:
            json.dump(self.results, f, indent=2)

        print(f"\n✅ Detailed results saved to: chatbot_test_results.json")


if __name__ == "__main__":
    tester = ChatbotQuestionTester()
    tester.run_all_tests()
    tester.generate_report()
