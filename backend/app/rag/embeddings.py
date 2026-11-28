"""Local embedding providers.

Production uses intfloat/multilingual-e5-base via sentence-transformers.
The hashing backend exists only when EMBEDDING_BACKEND=hashing is set explicitly
(offline tests). It is not a cloud fallback and is not selected automatically.
"""

from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("optimind.rag.embeddings")


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers."""

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


class HashingEmbeddingProvider:
    """Deterministic local bag-of-tokens embedder for offline tests."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        tokens = re.findall(r"[a-z0-9]{3,}", text.lower())
        vec = [0.0] * self.dim
        if not tokens:
            vec[0] = 1.0
            return vec
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[index] += sign
        norm = math.sqrt(sum(value * value for value in vec)) or 1.0
        return [value / norm for value in vec]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._embed(query)


class SentenceTransformerE5Provider:
    """Local HuggingFace sentence-transformers provider for multilingual-e5-base."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(model_name)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load local embedding model '{model_name}': {exc}"
            ) from exc

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prefixed = [f"passage: {t}" for t in texts]
        vectors = self._model.encode(prefixed, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, query: str) -> list[float]:
        vec = self._model.encode([f"query: {query}"], normalize_embeddings=True)[0]
        return vec.tolist()


@lru_cache
def get_embedding_provider(model_name: str | None = None) -> EmbeddingProvider:
    """Return the configured local embedding provider."""
    settings = get_settings()
    backend = settings.embedding_backend.strip().lower()
    if backend == "hashing":
        logger.warning(
            "EMBEDDING_BACKEND=hashing is active. This deterministic test embedder is not the production E5 model."
        )
        return HashingEmbeddingProvider()
    if backend != "sentence_transformers":
        raise RuntimeError(
            f"Unsupported EMBEDDING_BACKEND '{settings.embedding_backend}'. "
            "Use 'sentence_transformers' or the explicit test value 'hashing'."
        )
    target = model_name or settings.embedding_model
    logger.info("Initializing local embedding model: %s", target)
    return SentenceTransformerE5Provider(target)
