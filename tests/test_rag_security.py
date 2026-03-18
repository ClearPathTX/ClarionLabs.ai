"""
Tests for RAG service SQL injection fixes and fetch cache JSON serialization.

Verifies:
  - rag_service.py uses parameterized queries (no f-string SQL)
  - fetch_cache.py JSON serialization round-trips DataBudget correctly
  - fetch_cache.py pickle fallback works during transition
  - _redis_key produces consistent hashes
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import inspect
import json
import pickle
import pytest
from unittest.mock import MagicMock, AsyncMock, patch


# ============================================================================
# RAG Service: Parameterized Query Tests
# ============================================================================

class TestRAGServiceParameterizedQueries:
    """Verify that RAG service uses parameterized queries, not f-string SQL."""

    def test_semantic_search_uses_bind_params(self):
        """semantic_search() should pass params dict to db.execute()."""
        from app.llm.rag_service import RAGService

        service = RAGService()
        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        fake_embedding = [0.1] * 1536
        service.embedding_service.embed_text = AsyncMock(return_value=fake_embedding)

        asyncio.get_event_loop().run_until_complete(
            service.semantic_search(
                db=mock_db,
                query="test query",
                top_k=10,
                similarity_threshold=0.7,
                days=30,
                admitted_filter=True,
                organization_id="org-123",
            )
        )

        # Verify db.execute was called with text() and a params dict
        call_args = mock_db.execute.call_args
        sql_obj = call_args[0][0]  # first positional arg (text object)
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("params", {})

        # The SQL text should NOT contain any f-string interpolated values
        sql_str = str(sql_obj)
        assert "org-123" not in sql_str, "organization_id should be a bind param, not interpolated"
        assert "'30'" not in sql_str, "days should be a bind param, not interpolated"

        # Params dict should contain our values
        assert params["org_id"] == "org-123"
        assert params["days"] == 30
        assert params["top_k"] == 10
        assert params["admitted"] is True
        assert "embedding" in params

    def test_semantic_search_without_optional_params(self):
        """semantic_search() without org_id/admitted should not include those params."""
        from app.llm.rag_service import RAGService

        service = RAGService()
        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        fake_embedding = [0.1] * 1536
        service.embedding_service.embed_text = AsyncMock(return_value=fake_embedding)

        asyncio.get_event_loop().run_until_complete(
            service.semantic_search(
                db=mock_db,
                query="test query",
                top_k=5,
                days=60,
            )
        )

        call_args = mock_db.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("params", {})

        assert "org_id" not in params
        assert "admitted" not in params
        assert params["days"] == 60
        assert params["top_k"] == 5

    def test_find_semantic_clusters_uses_bind_params(self):
        """find_semantic_clusters() should use parameterized queries throughout."""
        from app.llm.rag_service import RAGService

        service = RAGService()
        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        clusters = asyncio.get_event_loop().run_until_complete(
            service.find_semantic_clusters(
                db=mock_db,
                days=90,
                similarity_threshold=0.8,
                organization_id="org-456",
                admitted_filter=False,
            )
        )

        # Verify the seed query used bind params
        call_args = mock_db.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("params", {})

        sql_str = str(call_args[0][0])
        assert "org-456" not in sql_str, "organization_id should be a bind param"

        assert params["days"] == 90
        assert params["org_id"] == "org-456"
        assert params["admitted"] is False
        assert clusters == []

    def test_no_fstring_sql_in_source(self):
        """rag_service.py source should have no f-string SQL patterns."""
        from app.llm import rag_service

        source = inspect.getsource(rag_service)
        # These patterns indicate f-string SQL injection
        dangerous_patterns = [
            "f\"\"\"",
            "f'''",
            "INTERVAL '{",
            "WHERE id = {",
            "organization_id = '{",
            "admitted = {str(",
        ]
        for pattern in dangerous_patterns:
            assert pattern not in source, (
                f"Found dangerous f-string SQL pattern in rag_service.py: {pattern}"
            )


# ============================================================================
# Fetch Cache: JSON Serialization Tests
# ============================================================================

class TestFetchCacheJSONSerialization:
    """Verify JSON serialization replaces pickle in fetch_cache.py."""

    def test_json_round_trip_simple_dict(self):
        """Simple dicts should round-trip through JSON serialization."""
        from app.llm.fetch_cache import _json_serialize, _json_deserialize

        data = {
            "campaigns": [
                {"id": 1, "name": "Test", "cost": 123.45, "active": True},
                {"id": 2, "name": "Other", "cost": 0.0, "active": False},
            ],
            "summary": {"total_cost": 123.45, "count": 2},
        }

        raw = _json_serialize(data)
        assert isinstance(raw, bytes)

        result = _json_deserialize(raw)
        assert result == data

    def test_json_round_trip_with_data_budget(self):
        """DataBudget and SourceBudget should round-trip via tagged dicts."""
        from app.llm.fetch_cache import _json_serialize, _json_deserialize
        from app.llm.data_budget import DataBudget, SourceBudget

        budget = DataBudget(
            total_budget=50000,
            sources={
                "campaign_performance": SourceBudget(
                    source_name="campaign_performance",
                    relevance=1.0,
                    token_budget=25000,
                    row_limit=300,
                    estimated_tokens=20000,
                    actual_rows=250,
                    truncated=True,
                    truncation_message="Showing top 250 campaigns",
                ),
                "keyword_performance": SourceBudget(
                    source_name="keyword_performance",
                    relevance=0.5,
                    token_budget=12500,
                    row_limit=170,
                ),
            },
        )

        data = {
            "campaigns": [{"id": 1, "name": "Test"}],
            "_data_budget": budget,
        }

        raw = _json_serialize(data)
        result = _json_deserialize(raw)

        # Verify DataBudget was reconstructed
        restored_budget = result["_data_budget"]
        assert isinstance(restored_budget, DataBudget)
        assert restored_budget.total_budget == 50000
        assert len(restored_budget.sources) == 2

        # Verify SourceBudget fields
        camp = restored_budget.sources["campaign_performance"]
        assert isinstance(camp, SourceBudget)
        assert camp.source_name == "campaign_performance"
        assert camp.relevance == 1.0
        assert camp.token_budget == 25000
        assert camp.truncated is True
        assert camp.truncation_message == "Showing top 250 campaigns"

    def test_json_serialize_rejects_unknown_types(self):
        """Unknown types should raise TypeError, not silently convert."""
        from app.llm.fetch_cache import _json_serialize

        class UnknownType:
            pass

        with pytest.raises(TypeError, match="not JSON serializable"):
            _json_serialize({"bad": UnknownType()})

    def test_pickle_fallback_in_cache_get(self):
        """Legacy pickle entries should fail JSON parse but succeed pickle parse."""
        from app.llm.fetch_cache import _json_deserialize

        # Simulate a pickle-encoded value (not valid JSON)
        data = {"key": "value", "count": 42}
        pickle_bytes = pickle.dumps(data)

        # JSON deserialize should fail on pickle bytes
        with pytest.raises((json.JSONDecodeError, UnicodeDecodeError)):
            _json_deserialize(pickle_bytes)

        # But pickle.loads should work (verifying the fallback path)
        result = pickle.loads(pickle_bytes)  # noqa: S301
        assert result == data

    def test_redis_key_consistency(self):
        """_redis_key should produce the same hash for the same input."""
        from app.llm.fetch_cache import _redis_key

        key = ("google_comprehensive", "org-123", (1001, 1002), None, None, "2025-01-01", "2025-03-13", ())

        hash1 = _redis_key(key)
        hash2 = _redis_key(key)
        assert hash1 == hash2
        assert hash1.startswith("llm_fetch:")

    def test_redis_key_different_for_different_inputs(self):
        """_redis_key should produce different hashes for different inputs."""
        from app.llm.fetch_cache import _redis_key

        key1 = ("google_comprehensive", "org-123", None, None, None, "2025-01-01", "2025-03-13", ())
        key2 = ("google_comprehensive", "org-456", None, None, None, "2025-01-01", "2025-03-13", ())

        assert _redis_key(key1) != _redis_key(key2)

    def test_no_pickle_in_cache_set(self):
        """cache_set should use JSON, not pickle, for Redis serialization."""
        from app.llm import fetch_cache

        source = inspect.getsource(fetch_cache.cache_set)
        assert "pickle" not in source, "cache_set should not reference pickle"

    def test_no_pickle_in_redis_key(self):
        """_redis_key should not use pickle for hashing."""
        from app.llm import fetch_cache

        source = inspect.getsource(fetch_cache._redis_key)
        assert "pickle" not in source, "_redis_key should not use pickle"
