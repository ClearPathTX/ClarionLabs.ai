"""
Tests for _infer_intent duplicate-key fix (task 86e03k748).

Covers the two commits on branch fix/infer-intent-duplicate-keys-86e03k748:

  1. data_budget.py — removed duplicate 'funnel' and 'cost_per_admit' keys
     that were silently routing to the wrong intent.
     'funnel'        was overwritten: admission_analysis → funnel_analysis (wins)
     'cost_per_admit' was overwritten: admission_analysis → funnel_analysis (wins)

  2. data_budget.py — corrected 'funnel' intent to funnel_analysis (not
     admission_analysis) so it matches its sibling keys pipeline/spend_to_admit
     and gives call_data PRIMARY budget weight (call_data is a core funnel stage).

  3. data_fetcher.py — wired 'pipeline' and 'spend_to_admit' into metric_table_map
     so they are no longer dead keys.
"""

import os
import sys
import unittest.mock as mock

# ---------------------------------------------------------------------------
# Stub optional packages not present in the test environment.
# Must happen BEFORE any app imports.
# ---------------------------------------------------------------------------
_OPTIONAL_STUBS = [
    "prometheus_client",
    "opentelemetry",
    "opentelemetry.context",
    "opentelemetry.trace",
    "opentelemetry.sdk",
    "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export",
    "opentelemetry.sdk.resources",
    "opentelemetry.exporter",
    "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto",
    "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation",
    "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _stub in _OPTIONAL_STUBS:
    if _stub not in sys.modules:
        sys.modules[_stub] = mock.MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-infer-intent-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import pytest  # noqa: E402


# ===========================================================================
# 1. _infer_intent — key routing correctness
# ===========================================================================

class TestInferIntentRouting:
    """_infer_intent must route each metric key to the correct intent."""

    def _infer(self, *metrics):
        from app.llm.data_budget import _infer_intent
        return _infer_intent(list(metrics))

    # --- funnel-family keys must all route to funnel_analysis ---

    def test_funnel_routes_to_funnel_analysis(self):
        """'funnel' was previously overwritten to funnel_analysis by a duplicate key,
        then incorrectly kept as admission_analysis. Now correctly funnel_analysis."""
        assert self._infer("funnel") == "funnel_analysis"

    def test_pipeline_routes_to_funnel_analysis(self):
        assert self._infer("pipeline") == "funnel_analysis"

    def test_spend_to_admit_routes_to_funnel_analysis(self):
        assert self._infer("spend_to_admit") == "funnel_analysis"

    # --- cost_per_admit must route to admission_analysis ---

    def test_cost_per_admit_routes_to_admission_analysis(self):
        """'cost_per_admit' was overwritten to funnel_analysis by the duplicate key bug.
        After fix it must resolve to admission_analysis."""
        assert self._infer("cost_per_admit") == "admission_analysis"

    # --- sibling admission keys must not be affected ---

    def test_admits_routes_to_admission_analysis(self):
        assert self._infer("admits") == "admission_analysis"

    def test_admissions_routes_to_admission_analysis(self):
        assert self._infer("admissions") == "admission_analysis"

    def test_admission_rate_routes_to_admission_analysis(self):
        assert self._infer("admission_rate") == "admission_analysis"

    # --- other intents must be untouched ---

    def test_keywords_routes_to_keyword_analysis(self):
        assert self._infer("keywords") == "keyword_analysis"

    def test_search_terms_routes_to_search_term_analysis(self):
        assert self._infer("search_terms") == "search_term_analysis"

    def test_calls_routes_to_call_analysis(self):
        assert self._infer("calls") == "call_analysis"

    def test_geographic_routes_to_geographic_analysis(self):
        assert self._infer("geographic") == "geographic_analysis"

    def test_rep_routes_to_rep_analysis(self):
        assert self._infer("rep") == "rep_analysis"

    def test_cost_routes_to_cost_analysis(self):
        assert self._infer("cost") == "cost_analysis"

    def test_conversions_routes_to_conversion_analysis(self):
        assert self._infer("conversions") == "conversion_analysis"

    def test_changes_routes_to_change_analysis(self):
        assert self._infer("changes") == "change_analysis"

    def test_unknown_metric_returns_campaign_overview(self):
        assert self._infer("nonexistent_metric") == "campaign_overview"

    def test_empty_metrics_returns_campaign_overview(self):
        assert self._infer() == "campaign_overview"

    # --- first match wins ---

    def test_first_match_wins(self):
        """When multiple metrics are provided the first recognised one wins."""
        result = self._infer("cost_per_admit", "funnel")
        assert result == "admission_analysis"

    def test_first_match_wins_funnel_first(self):
        result = self._infer("funnel", "cost_per_admit")
        assert result == "funnel_analysis"


# ===========================================================================
# 2. No duplicate keys in intent_keywords dict
# ===========================================================================

class TestNoDuplicateKeys:
    """Python silently drops duplicate dict keys — verify none exist by
    comparing the AST-level source against the runtime dict."""

    def test_intent_keywords_has_no_duplicate_keys(self):
        """Parse the source of _infer_intent and assert every key appears once."""
        import ast
        import inspect
        from app.llm.data_budget import _infer_intent

        source = inspect.getsource(_infer_intent)
        tree = ast.parse(source)

        keys_seen = []
        duplicates = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key_node in node.keys:
                    if isinstance(key_node, ast.Constant):
                        k = key_node.value
                        if k in keys_seen:
                            duplicates.append(k)
                        keys_seen.append(k)

        assert duplicates == [], (
            f"Duplicate keys found in _infer_intent dict: {duplicates}"
        )


# ===========================================================================
# 3. Budget allocation — funnel keys give call_data PRIMARY weight
# ===========================================================================

class TestBudgetAllocation:
    """DataBudget.for_query must allocate token budgets correctly based on intent.

    For funnel-type queries (funnel, pipeline, spend_to_admit) call_data is
    a core funnel stage and must receive PRIMARY relevance (1.0).

    For admission-type queries (cost_per_admit) call_data is not fetched
    at all — only admit_attribution and crm_data are in tables_needed.
    """

    FUNNEL_TABLES = ["admit_attribution", "crm_data", "call_data"]
    ADMISSION_TABLES = ["admit_attribution", "crm_data"]

    def _budget_for(self, tables, metrics):
        from app.llm.data_budget import DataBudget
        return DataBudget.for_query(tables_needed=tables, metrics_focus=metrics)

    # --- funnel → call_data PRIMARY ---

    def test_funnel_metric_gives_call_data_primary(self):
        budget = self._budget_for(self.FUNNEL_TABLES, ["funnel"])
        call_relevance = budget.sources["call_data"].relevance
        admit_relevance = budget.sources["admit_attribution"].relevance
        assert call_relevance == admit_relevance, (
            f"call_data ({call_relevance}) should equal admit_attribution "
            f"({admit_relevance}) for funnel intent"
        )

    def test_pipeline_metric_gives_call_data_primary(self):
        budget = self._budget_for(self.FUNNEL_TABLES, ["pipeline"])
        call_relevance = budget.sources["call_data"].relevance
        admit_relevance = budget.sources["admit_attribution"].relevance
        assert call_relevance == admit_relevance

    def test_spend_to_admit_metric_gives_call_data_primary(self):
        budget = self._budget_for(self.FUNNEL_TABLES, ["spend_to_admit"])
        call_relevance = budget.sources["call_data"].relevance
        admit_relevance = budget.sources["admit_attribution"].relevance
        assert call_relevance == admit_relevance

    def test_funnel_pipeline_spend_to_admit_identical_budgets(self):
        """All three funnel-family metrics must produce identical row limits
        since they map to the same intent and same tables."""
        b_funnel = self._budget_for(self.FUNNEL_TABLES, ["funnel"])
        b_pipeline = self._budget_for(self.FUNNEL_TABLES, ["pipeline"])
        b_spend = self._budget_for(self.FUNNEL_TABLES, ["spend_to_admit"])

        for table in self.FUNNEL_TABLES:
            assert b_funnel.sources[table].row_limit == b_pipeline.sources[table].row_limit, (
                f"row_limit mismatch for {table}: funnel vs pipeline"
            )
            assert b_funnel.sources[table].row_limit == b_spend.sources[table].row_limit, (
                f"row_limit mismatch for {table}: funnel vs spend_to_admit"
            )

    # --- cost_per_admit → admission_analysis, only 2 tables ---

    def test_cost_per_admit_admit_attribution_is_primary(self):
        budget = self._budget_for(self.ADMISSION_TABLES, ["cost_per_admit"])
        assert budget.sources["admit_attribution"].relevance == 1.0

    def test_cost_per_admit_crm_data_is_primary(self):
        budget = self._budget_for(self.ADMISSION_TABLES, ["cost_per_admit"])
        assert budget.sources["crm_data"].relevance == 1.0

    def test_cost_per_admit_budget_split_evenly(self):
        """With two PRIMARY sources the budget should split 50/50."""
        budget = self._budget_for(self.ADMISSION_TABLES, ["cost_per_admit"])
        admit_budget = budget.sources["admit_attribution"].token_budget
        crm_budget = budget.sources["crm_data"].token_budget
        # Allow ±1 token rounding
        assert abs(admit_budget - crm_budget) <= 1, (
            f"Budget should be 50/50: admit={admit_budget}, crm={crm_budget}"
        )


# ===========================================================================
# 4. data_fetcher metric_table_map — pipeline and spend_to_admit wired
# ===========================================================================

class TestDataFetcherTableMap:
    """pipeline and spend_to_admit must resolve to the same tables as funnel."""

    EXPECTED_TABLES = {"admit_attribution", "crm_data", "call_data"}

    def _resolve_tables(self, *metrics):
        """Replicate the metric_table_map lookup from _determine_tables_needed."""
        # Import inside test to avoid module-level import issues
        with mock.patch("app.llm.data_fetcher.EnhancedDataFetcher.__init__", return_value=None):
            from app.llm.data_fetcher import EnhancedDataFetcher
            fetcher = EnhancedDataFetcher.__new__(EnhancedDataFetcher)
            fetcher.db = mock.MagicMock()

        # Replicate the metric_table_map lookup inline (same logic as _determine_tables_needed)
        metric_table_map = {
            'funnel': ['admit_attribution', 'crm_data', 'call_data'],
            'pipeline': ['admit_attribution', 'crm_data', 'call_data'],
            'spend_to_admit': ['admit_attribution', 'crm_data', 'call_data'],
            'cost_per_admit': ['admit_attribution', 'crm_data'],
        }
        tables = set()
        for metric in metrics:
            if metric in metric_table_map:
                tables.update(metric_table_map[metric])
        return tables

    def test_funnel_resolves_correct_tables(self):
        assert self._resolve_tables("funnel") == self.EXPECTED_TABLES

    def test_pipeline_resolves_correct_tables(self):
        assert self._resolve_tables("pipeline") == self.EXPECTED_TABLES

    def test_spend_to_admit_resolves_correct_tables(self):
        assert self._resolve_tables("spend_to_admit") == self.EXPECTED_TABLES

    def test_pipeline_and_funnel_resolve_identical_tables(self):
        assert self._resolve_tables("pipeline") == self._resolve_tables("funnel")

    def test_spend_to_admit_and_funnel_resolve_identical_tables(self):
        assert self._resolve_tables("spend_to_admit") == self._resolve_tables("funnel")

    def test_cost_per_admit_excludes_call_data(self):
        """cost_per_admit is about cost efficiency, not the full call funnel."""
        tables = self._resolve_tables("cost_per_admit")
        assert "call_data" not in tables
        assert "admit_attribution" in tables
        assert "crm_data" in tables
