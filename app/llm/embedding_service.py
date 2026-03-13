"""
Embedding Service for Call Notes RAG

Generates and manages embeddings for semantic search over call notes.
Uses OpenAI text-embedding-3-small (1536 dimensions).

Singleton pattern to reuse client connections.
"""

import asyncio
import threading
from typing import List, Optional, Tuple
from loguru import logger
import openai
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)
import os


# Embedding model version tracking.
# Bump this when changing the model so tables storing embeddings can detect
# stale vectors and trigger re-embedding.
EMBEDDING_MODEL_NAME = "text-embedding-3-small"
EMBEDDING_MODEL_VERSION = "oai-te3s-v1"  # provider-model-revision
EMBEDDING_DIMENSIONS = 1536


class EmbeddingService:
    """Singleton service for generating embeddings using OpenAI."""

    _instance = None
    _lock = threading.Lock()  # ✓ Use threading.Lock for synchronous __new__

    def __new__(cls):
        """Thread-safe singleton creation using double-checked locking."""
        if cls._instance is None:
            with cls._lock:  # Acquire lock before second check
                if cls._instance is None:  # Double-checked locking pattern
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, client=None):
        """Initialize OpenAI client if not already initialized.

        Args:
            client: Optional pre-configured OpenAI client (for testing/DI).
                    If provided, skips API key lookup.
        """
        if not hasattr(self, "client"):
            if client is not None:
                # Dependency injection path
                self.client = client
                self.api_key = "injected"
            else:
                self.api_key = os.getenv("OPENAI_API_KEY")
                if not self.api_key:
                    raise ValueError("OPENAI_API_KEY environment variable not set")
                self.client = openai.OpenAI(api_key=self.api_key)

            self.model = EMBEDDING_MODEL_NAME
            self.model_version = EMBEDDING_MODEL_VERSION
            self.embedding_dim = EMBEDDING_DIMENSIONS
            logger.info(f"EmbeddingService initialized (model: {self.model}, version: {self.model_version}, dims: {self.embedding_dim})")

    @classmethod
    def reset(cls) -> None:
        """Reset singleton state. Use in tests to inject a fresh instance."""
        with cls._lock:
            cls._instance = None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((openai.RateLimitError, openai.APIConnectionError)),
    )
    def _embed_batch_sync(self, texts: List[str]) -> List[List[float]]:
        """
        Embed a batch of texts using OpenAI API (synchronous).

        Args:
            texts: List of text strings to embed

        Returns:
            List of embedding vectors (each is List[float])

        Raises:
            openai.RateLimitError: If rate limited (retries automatically)
            openai.APIConnectionError: If connection fails (retries automatically)
        """
        if not texts or len(texts) == 0:
            return []

        # Clean texts: remove None, empty strings, and limit length
        cleaned_texts = []
        original_indices = []
        for idx, text in enumerate(texts):
            if text and isinstance(text, str):
                # Truncate to 8000 characters to stay well under token limits
                cleaned_text = text.strip()[:8000]
                if cleaned_text:
                    cleaned_texts.append(cleaned_text)
                    original_indices.append(idx)

        if not cleaned_texts:
            logger.warning(f"All texts were empty or invalid")
            return [None] * len(texts)

        try:
            logger.info(f"Embedding {len(cleaned_texts)} texts...")
            response = self.client.embeddings.create(
                input=cleaned_texts,
                model=self.model,
            )

            # Map back to original order using tracked indices
            embeddings = [None] * len(texts)
            for i, embedding_obj in enumerate(response.data):
                embeddings[original_indices[i]] = embedding_obj.embedding

            logger.info(f"✓ Successfully embedded {len(cleaned_texts)} texts")
            return embeddings

        except openai.APIError as e:
            logger.error(f"OpenAI API error: {str(e)}")
            raise

    async def embed_text(self, text: str) -> Optional[List[float]]:
        """
        Embed a single text string.

        Args:
            text: Text to embed

        Returns:
            Embedding vector (List[float]) or None if failed
        """
        result = await self.embed_batch([text])
        return result[0] if result else None

    async def embed_batch(self, texts: List[str], batch_size: int = 100) -> List[Optional[List[float]]]:
        """
        Embed multiple texts in batches (OpenAI supports up to 2048 per request).

        Args:
            texts: List of texts to embed
            batch_size: Number of texts per API call (default 100)

        Returns:
            List of embedding vectors (may contain None for failed items)
        """
        if not texts:
            return []

        all_embeddings = []

        # Process in batches
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            logger.info(f"Processing batch {i // batch_size + 1} ({len(batch)} texts)...")

            # Use asyncio to offload to thread pool (OpenAI client is synchronous)
            loop = asyncio.get_event_loop()
            embeddings = await loop.run_in_executor(None, self._embed_batch_sync, batch)
            all_embeddings.extend(embeddings)

            # Small delay between batches to avoid rate limiting
            if i + batch_size < len(texts):
                await asyncio.sleep(0.1)

        return all_embeddings

    @staticmethod
    def estimate_cost(num_texts: int, avg_tokens_per_text: int = 20) -> Tuple[float, str]:
        """
        Estimate the cost of embedding texts.

        OpenAI text-embedding-3-small: $0.02 per 1 million tokens

        Args:
            num_texts: Number of texts to embed
            avg_tokens_per_text: Average tokens per text (default 20)

        Returns:
            Tuple of (cost_in_dollars, formatted_string)
        """
        total_tokens = num_texts * avg_tokens_per_text
        cost_per_million = 0.02  # text-embedding-3-small price
        cost = (total_tokens / 1_000_000) * cost_per_million

        return cost, f"${cost:.4f} ({total_tokens:,} tokens)"

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """
        Rough estimate of token count (actual tokenization would be more accurate).
        Typically: 1 token ≈ 4 characters for English text.

        Args:
            text: Text to estimate

        Returns:
            Estimated token count
        """
        return len(text) // 4

    @staticmethod
    def get_embedding_dimensions() -> int:
        """Get the dimension of embeddings produced by this service."""
        return 1536  # text-embedding-3-small always returns 1536 dimensions
