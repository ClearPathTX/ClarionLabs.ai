"""
Quick test to verify the keyword CPA bug fixes work correctly
"""
import sys
sys.path.append('.')

from dotenv import load_dotenv
load_dotenv(override=True)

from app.db.session import SessionLocal
from app.llm.insights_generator import InsightsGenerator
import asyncio

async def test_keyword_cpa_question():
    db = SessionLocal()

    try:
        print("=" * 100)
        print("TESTING KEYWORD CPA QUESTION WITH ALL FIXES")
        print("=" * 100)
        print()

        question = "Which keywords in campaign Wellness Haven have the best cost per conversion?"
        print(f"Question: {question}")
        print()
        print("Generating answer...")
        print()

        insights_gen = InsightsGenerator(db)
        result = await insights_gen.generate_smart_insight(
            user_message=question,
            conversation_history=None
        )

        print("=" * 100)
        print("CHATBOT ANSWER:")
        print("=" * 100)
        print(result["response"])
        print()
        print("=" * 100)
        print("DATA SUMMARY:")
        print("=" * 100)
        print(result.get("data_summary"))
        print()

    finally:
        db.close()

if __name__ == "__main__":
    asyncio.run(test_keyword_cpa_question())
