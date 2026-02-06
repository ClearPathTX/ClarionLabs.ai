"""
Test suite for call notes query detection and routing.

Validates that the _is_call_notes_query() function correctly:
1. Detects call notes questions (true positives)
2. Does NOT detect Meta ads questions (true negatives)
3. Handles edge cases and compound queries
"""

import pytest
import sys
sys.path.insert(0, '/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai')

from app.routes.meta_analyst_api import _is_call_notes_query


class TestCallNotesQueryDetection:
    """Test query detection accuracy for call notes vs Meta ads."""

    # ==================== TRUE POSITIVES ====================
    # These should be detected as call notes queries

    @pytest.mark.parametrize("query", [
        # Direct call notes mentions
        "What barriers blocked admissions last month?",
        "Show me call notes with voicemail issues",
        "Analyze the call notes",
        "Review call patterns",

        # Admission-related
        "Why aren't people being admitted?",
        "What's blocking admissions?",
        "Admission barriers analysis",
        "Why didn't patients get admitted?",

        # Barrier-specific
        "Compare voicemail vs insurance barriers",
        "Which barriers are most common?",
        "Top reasons for rejection",
        "List all barriers preventing admission",

        # Substances
        "Admission rate for alcohol vs meth patients",
        "Which substance users have highest admission?",
        "Opioid patients conversion rate",
        "Cocaine and marijuana comparison",
        "Benzo users admission patterns",

        # Insurance/cost
        "Medicaid issues blocking admissions",
        "Insurance problem analysis",
        "Cost concerns vs other barriers",
        "How many people cite insurance?",

        # Motivators
        "Family involved vs court ordered",
        "Self-motivated patients",
        "Employer pressure cases",

        # Strategic/leadership
        "What's the biggest barrier to treatment?",
        "Biggest quick win to improve admissions?",
        "Simple fix for admission rates?",
        "Most surprising barrier?",

        # Treatment/lead context
        "Show me lead conversion patterns",
        "Treatment facility performance",
        "Lead admission outcomes",
    ])
    def test_call_notes_queries_true_positives(self, query):
        """These queries SHOULD route to call notes."""
        result = _is_call_notes_query(query)
        assert result is True, f"Failed: Query should be detected as call notes: '{query}'"

    # ==================== TRUE NEGATIVES ====================
    # These should NOT be detected as call notes (route to Meta ads)

    @pytest.mark.parametrize("query", [
        # Direct Meta mentions
        "Show me Meta ad performance",
        "How are my Facebook campaigns doing?",
        "Compare Instagram vs Facebook",
        "What's my Meta spend?",

        # Meta metrics with generic time periods
        "What's my Facebook CTR this month?",
        "Show me Meta impressions last week",
        "Meta campaign trends this month",
        "Facebook performance for the past 30 days",

        # Meta demographics (should NOT trigger on age/gender alone)
        "Show demographic breakdown by age and gender on Meta",
        "Geographic breakdown of my Facebook ads",
        "Age breakdown on Instagram",
        "Gender-based performance on Meta",

        # Meta comparisons
        "Compare this month to last month on Facebook",
        "Meta campaign comparison",
        "Which Facebook campaign is better?",
        "Compare my Instagram vs Facebook performance",

        # Meta trends and patterns
        "Are my Meta campaigns improving?",
        "Facebook trends this quarter",
        "My Instagram spending patterns",
        "Worsening performance on Meta",

        # Meta ROI/metrics
        "What's my Facebook CPL?",
        "Calculate my Meta ROAS",
        "Show me Facebook conversion rates",
        "Meta budget allocation",
        "Facebook impression trends",
        "Click rate on Instagram",

        # Generic analytics (no call context)
        "Rate my campaigns",
        "What percentage of budget to Facebook?",
        "How many impressions did I get?",
        "Monthly analytics",
        "Period comparison for ads",
    ])
    def test_meta_queries_true_negatives(self, query):
        """These queries should NOT route to call notes."""
        result = _is_call_notes_query(query)
        assert result is False, f"Failed: Query should NOT be detected as call notes: '{query}'"

    # ==================== EDGE CASES ====================
    # Ambiguous queries with context clues

    @pytest.mark.parametrize("query,expected", [
        ("Show me Meta performance AND call notes barriers", False),
        ("Compare call notes barriers with treatment facility success", True),
        ("Conversion rate for lead intake", True),
        ("Lead generation campaigns", False),
        ("Admissions barriers", True),
        ("Admitted vs not admitted", True),
        ("Admission rate trend", True),
        ("Barriers to treatment admission", True),
        ("Are voicemail barriers decreasing?", True),
        ("Insurance NOT a barrier?", True),
        ("Can you analyze call notes?", True),
        ("Help me understand barriers", True),
        ("How do you calculate admission rate?", True),
    ])
    def test_edge_cases(self, query, expected):
        """Test ambiguous/edge case queries."""
        result = _is_call_notes_query(query)
        assert result == expected, f"Expected {expected} for: '{query}', got {result}"

    # ==================== WORD BOUNDARY TESTS ====================
    # Ensure word boundaries prevent false matches

    def test_word_boundaries(self):
        """
        Test that word boundaries prevent false matches.
        E.g., "administer" should NOT match "admit"
        """
        # "generate" should not match "trend"
        assert _is_call_notes_query("I can generate reports") is False

        # "readmission" should match "admission" (word boundary handles this)
        # Actually, readmission should NOT match since we need \badmission\b
        assert _is_call_notes_query("What about readmission?") is False

        # But "admission" alone should match
        assert _is_call_notes_query("What about admission?") is True


class TestFalsePositiveRegression:
    """
    Tests to prevent regression of known false positives from original implementation.
    These are real queries that were incorrectly routed in the old system.
    """

    @pytest.mark.parametrize("query", [
        "What's my Facebook CTR **this month**?",  # FALSE POSITIVE: "month"
        "Show demographic breakdown by **age**",  # FALSE POSITIVE: "age"
        "Geographic breakdown of my Meta campaigns",  # FALSE POSITIVE: "geographic"
        "Show me trends in Facebook performance",  # FALSE POSITIVE: "trend"
        "Is my Meta performance improving?",  # FALSE POSITIVE: "improving"
        "What percentage of my budget is spent?",  # FALSE POSITIVE: "percentage"
        "How many clicks did I get?",  # FALSE POSITIVE: "how many"
        "Compare this period to last period",  # FALSE POSITIVE: "comparison", "period"
        "Show my campaign spending rate",  # FALSE POSITIVE: "rate"
        "Male vs female audience performance",  # FALSE POSITIVE: "male", "female"
        "What's my ROAS for Facebook?",  # FALSE POSITIVE: "roi" (similar term)
        "Show me facility information",  # FALSE POSITIVE: "facility" (without treatment context)
    ])
    def test_no_false_positives_from_known_issues(self, query):
        """
        These queries previously triggered false positives but should NOT
        when routed through Meta ads analyzer.
        """
        result = _is_call_notes_query(query)
        assert result is False, (
            f"REGRESSION: Known false positive not fixed. "
            f"Query routed to call notes when should go to Meta ads: '{query}'"
        )


class TestRobustness:
    """Test robustness to case variations, whitespace, etc."""

    def test_case_insensitivity(self):
        """Should detect regardless of case."""
        assert _is_call_notes_query("ADMISSION BARRIERS") is True
        assert _is_call_notes_query("admission barriers") is True
        assert _is_call_notes_query("Admission Barriers") is True
        assert _is_call_notes_query("AdMiSsIoN bArRiErS") is True

    def test_extra_whitespace(self):
        """Should handle extra whitespace."""
        assert _is_call_notes_query("admission   barriers") is True
        assert _is_call_notes_query("  admission barriers  ") is True
        assert _is_call_notes_query("admission\nbarriers") is True

    def test_with_punctuation(self):
        """Should handle punctuation."""
        assert _is_call_notes_query("Admission barriers?") is True
        assert _is_call_notes_query("Admission barriers!") is True
        assert _is_call_notes_query("Admission barriers...") is True

    def test_empty_and_null(self):
        """Should handle empty/minimal input."""
        assert _is_call_notes_query("") is False
        assert _is_call_notes_query("   ") is False
        assert _is_call_notes_query("?") is False


if __name__ == "__main__":
    # Run with: pytest tests/test_call_notes_routing.py -v
    pytest.main([__file__, "-v", "--tb=short"])
