"""
RAG Service for Call Notes Semantic Analysis

Provides semantic search and clustering over call notes using pgvector.
Finds similar call notes and groups them into semantic clusters
to identify barrier patterns and reasons for non-admission.
"""

import asyncio
from typing import List, Dict, Optional, Tuple, Any
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger
import math

from app.llm.embedding_service import EmbeddingService


class RAGService:
    """Service for semantic search and clustering over embeddings."""

    def __init__(self):
        """Initialize RAG service with embedding service."""
        self.embedding_service = EmbeddingService()
        logger.info("✓ RAGService initialized")

    async def semantic_search(
        self,
        db: Session,
        query: str,
        top_k: int = 30,
        similarity_threshold: float = 0.65,
        days: int = 180,
        admitted_filter: Optional[bool] = None,
        organization_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Search for semantically similar call notes to a query.

        Args:
            db: Database session
            query: Query text to find similar notes
            top_k: Number of results to return
            similarity_threshold: Minimum cosine similarity (0-1)
            days: Only search notes from last N days
            admitted_filter: Filter by admission status (True/False/None for all)

        Returns:
            List of similar call notes with similarity scores and metadata
        """
        try:
            # Generate embedding for query
            logger.info(f"Generating embedding for query: {query[:50]}...")
            query_embedding = await self.embedding_service.embed_text(query)

            if not query_embedding:
                logger.error("Failed to generate query embedding")
                return []

            # Format embedding as PostgreSQL vector string
            embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

            # Build parameterized SQL query
            params: Dict[str, Any] = {
                "embedding": embedding_str,
                "days": days,
                "top_k": top_k,
            }

            sql = """
            SELECT
                id,
                call_note,
                admitted,
                lead_created_at,
                campaign_name,
                contact_name,
                1 - (call_note_embedding <=> (:embedding)::vector) as similarity_score
            FROM crm_enhancement
            WHERE call_note IS NOT NULL
                AND call_note != ''
                AND call_note_embedding IS NOT NULL
                AND lead_created_at >= NOW() - INTERVAL '1 day' * :days
            """

            # Tenant isolation — defense-in-depth alongside RLS
            if organization_id:
                sql += "\n                AND organization_id = :org_id"
                params["org_id"] = organization_id

            # Add admission filter if specified
            if admitted_filter is not None:
                sql += "\n                AND admitted = :admitted"
                params["admitted"] = admitted_filter

            # Order by similarity and limit
            sql += """
            ORDER BY similarity_score DESC
            LIMIT :top_k
            """

            logger.info(f"Executing semantic search (top_k={top_k}, threshold={similarity_threshold})")
            result = db.execute(text(sql), params)
            rows = result.fetchall()

            # Format results
            results = []
            for row in rows:
                similarity = float(row.similarity_score)
                if similarity >= similarity_threshold:
                    results.append({
                        "id": row.id,
                        "call_note": row.call_note,
                        "admitted": row.admitted,
                        "created_at": row.lead_created_at.isoformat() if row.lead_created_at else None,
                        "campaign": row.campaign_name,
                        "contact_name": row.contact_name,
                        "similarity": round(similarity, 3),
                    })

            logger.info(f"✓ Found {len(results)} similar call notes (threshold: {similarity_threshold})")
            return results

        except Exception as e:
            logger.error(f"Error in semantic search: {str(e)}")
            raise

    async def find_semantic_clusters(
        self,
        db: Session,
        days: int = 180,
        similarity_threshold: float = 0.75,
        min_cluster_size: int = 10,
        admitted_filter: Optional[bool] = None,
        organization_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Find semantic clusters of call notes using database-driven greedy clustering.

        Groups similar notes together to identify barrier patterns.
        Uses pgvector HNSW index for efficient similarity search.

        Args:
            db: Database session
            days: Only cluster notes from last N days
            similarity_threshold: Minimum similarity for grouping (higher = tighter clusters)
            min_cluster_size: Minimum notes per cluster to return
            admitted_filter: Filter by admission status (True/False/None for all)

        Returns:
            List of semantic clusters with representatives and statistics
        """
        try:
            logger.info(f"Finding semantic clusters (threshold={similarity_threshold}, min_size={min_cluster_size})")

            # Step 1: Get seed note IDs (sample from all notes, limit to 200 seeds)
            seed_params: Dict[str, Any] = {"days": days}
            seed_query = """
            SELECT id
            FROM crm_enhancement
            WHERE call_note IS NOT NULL
                AND call_note != ''
                AND call_note_embedding IS NOT NULL
                AND lead_created_at >= NOW() - INTERVAL '1 day' * :days
            """
            if organization_id:
                seed_query += "\n                AND organization_id = :org_id"
                seed_params["org_id"] = organization_id
            if admitted_filter is not None:
                seed_query += "\n                AND admitted = :admitted"
                seed_params["admitted"] = admitted_filter

            # Sample every Nth note to get seed points (limit to avoid timeout)
            seed_query += """
            ORDER BY id
            LIMIT 150
            """

            result = db.execute(text(seed_query), seed_params)
            seed_ids = [row.id for row in result.fetchall()]

            if not seed_ids:
                logger.warning("No notes found for clustering")
                return []

            logger.info(f"Starting clustering with {len(seed_ids)} seed notes...")

            clusters = []
            used_ids = set()

            # Step 2: For each seed, find similar notes using database index
            for seed_idx, seed_id in enumerate(seed_ids):
                if seed_id in used_ids:
                    continue

                # Get seed note embedding
                seed_note_params: Dict[str, Any] = {"seed_id": seed_id}
                seed_sql = (
                    "SELECT id, call_note, admitted, campaign_name, contact_name, call_note_embedding"
                    " FROM crm_enhancement"
                    " WHERE id = :seed_id"
                )
                if organization_id:
                    seed_sql += " AND organization_id = :org_id"
                    seed_note_params["org_id"] = organization_id
                seed_result = db.execute(text(seed_sql), seed_note_params)
                seed_note = seed_result.fetchone()
                if not seed_note or not seed_note.call_note_embedding:
                    continue

                # Convert embedding to pgvector format
                embedding_str = str(seed_note.call_note_embedding)

                # Find similar notes using HNSW index (very fast!)
                similarity_params: Dict[str, Any] = {
                    "embedding_str": embedding_str,
                    "days_interval": days,
                    "similarity_threshold": similarity_threshold,
                }
                similarity_query = (
                    "SELECT"
                    " id,"
                    " call_note,"
                    " admitted,"
                    " campaign_name,"
                    " contact_name,"
                    " 1 - (call_note_embedding <=> :embedding_str::vector) as similarity"
                    " FROM crm_enhancement"
                    " WHERE call_note IS NOT NULL"
                    " AND call_note != ''"
                    " AND call_note_embedding IS NOT NULL"
                    " AND lead_created_at >= NOW() - :days_interval * INTERVAL '1 day'"
                    " AND 1 - (call_note_embedding <=> :embedding_str::vector) >= :similarity_threshold"
                )
                if organization_id:
                    similarity_query += " AND organization_id = :org_id"
                    similarity_params["org_id"] = organization_id
                if admitted_filter is not None:
                    similarity_query += " AND admitted = :admitted_filter"
                    similarity_params["admitted_filter"] = admitted_filter

                similarity_query += " ORDER BY similarity DESC LIMIT 200"

                similar_result = db.execute(text(similarity_query), similarity_params)
                similar_notes = similar_result.fetchall()

                # Filter out already clustered notes
                cluster_notes = [n for n in similar_notes if n.id not in used_ids]

                if len(cluster_notes) >= min_cluster_size:
                    # Add cluster
                    used_ids.update(n.id for n in cluster_notes)

                    # Calculate admission rate
                    admitted_count = sum(1 for n in cluster_notes if n.admitted)
                    admission_rate = (admitted_count / len(cluster_notes) * 100) if cluster_notes else 0

                    # Get top 3 examples
                    representatives = cluster_notes[:3]

                    clusters.append({
                        "cluster_id": len(clusters) + 1,
                        "size": len(cluster_notes),
                        "admission_rate": round(admission_rate, 1),
                        "admitted_count": admitted_count,
                        "examples": [
                            {
                                "id": note.id,
                                "text": note.call_note,
                                "admitted": note.admitted,
                            }
                            for note in representatives
                        ],
                        "keywords": self._extract_common_words(
                            [n.call_note for n in cluster_notes if n.call_note]
                        ),
                    })

                    logger.info(f"  Cluster {len(clusters)}: {len(cluster_notes)} notes, {admission_rate:.1f}% admission")

                if seed_idx % 20 == 0:
                    logger.info(f"  Progress: {seed_idx}/{len(seed_ids)} seeds processed")

            logger.info(f"✓ Found {len(clusters)} clusters (min_size={min_cluster_size})")
            return clusters

        except Exception as e:
            logger.error(f"Error in clustering: {str(e)}")
            raise

    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculate cosine similarity between two vectors."""
        if not vec1 or not vec2:
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        magnitude1 = math.sqrt(sum(a * a for a in vec1))
        magnitude2 = math.sqrt(sum(b * b for b in vec2))

        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return dot_product / (magnitude1 * magnitude2)

    @staticmethod
    def _extract_common_words(texts: List[str], top_n: int = 5) -> List[str]:
        """Extract most common words from a list of texts."""
        from collections import Counter
        import re

        # Common stop words to exclude
        stop_words = {
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "is", "was", "are", "be", "have", "has", "had", "do", "does",
            "did", "will", "would", "could", "should", "may", "might", "must",
            "can", "that", "this", "it", "with", "from", "by", "about", "as",
            "into", "through", "during", "before", "after", "above", "below",
            "up", "down", "out", "off", "over", "under", "again", "further",
            "then", "once", "here", "there", "when", "where", "why", "how",
            "all", "each", "every", "both", "few", "more", "most", "other",
            "some", "such", "no", "nor", "not", "only", "same", "so", "than",
            "too", "very", "just", "lvm", "voicemail"  # domain-specific
        }

        # Extract words
        all_words = []
        for text in texts:
            if text:
                words = re.findall(r"\b\w+\b", text.lower())
                all_words.extend([w for w in words if len(w) > 2 and w not in stop_words])

        # Get most common
        if all_words:
            counter = Counter(all_words)
            return [word for word, _ in counter.most_common(top_n)]

        return []

    @staticmethod
    def format_rag_context_for_claude(
        search_results: List[Dict[str, Any]],
        clusters: List[Dict[str, Any]],
    ) -> str:
        """
        Format RAG results into context string for Claude.

        Args:
            search_results: Results from semantic_search
            clusters: Results from find_semantic_clusters

        Returns:
            Formatted context string for inclusion in Claude prompt
        """
        context = "## RAG Context: Semantic Analysis of Call Notes\n\n"

        if search_results:
            context += "### Similar Call Notes (by semantic similarity):\n"
            for i, result in enumerate(search_results[:10], 1):
                note = result.get('call_note', '')
                similarity = result.get('similarity', 0)
                admitted = result.get('admitted', None)
                context += f"\n{i}. \"{note}\" (similarity: {similarity}, admitted: {admitted})"

        if clusters:
            context += "\n\n### Semantic Clusters (grouped patterns):\n"
            for i, cluster in enumerate(clusters[:10], 1):
                context += f"\n**Cluster {i}** ({cluster.get('size', len(cluster.get('notes', []))) } notes, {cluster.get('admission_rate', 0)}% admission)"
                context += f"\n- Examples: {'; '.join([e['text'] if isinstance(e, dict) else str(e) for e in cluster.get('examples', [])[:2]])}"
                context += f"\n- Keywords: {', '.join(cluster.get('keywords', []))}"

        return context
