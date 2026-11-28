"""Local ChromaDB persistent vector store with metadata filtering."""

from __future__ import annotations

from pathlib import Path

import chromadb

from app.core.config import get_settings
from app.rag.chunker import DocumentChunk


class LocalChromaVectorStore:
    """Persistent local ChromaDB store for document chunks."""

    def __init__(self, persist_dir: str | Path | None = None, collection_name: str = "kph_optimind_docs") -> None:
        target_dir = Path(persist_dir or get_settings().chroma_persist_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(target_dir))
        self._collection_name = collection_name
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_chunks(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        self._collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
            embeddings=embeddings,
        )

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        where: dict | None = None,
    ) -> list[dict]:
        count = self._collection.count()
        if count == 0:
            return []
        n_results = min(top_k, count)
        kwargs: dict = {
            "query_embeddings": [query_embedding],
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where

        res = self._collection.query(**kwargs)
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        hits: list[dict] = []
        for cid, doc, meta, dist in zip(ids, docs, metas, dists):
            # Chroma cosine distance = 1 - cosine_similarity
            score = max(0.0, min(1.0, 1.0 - float(dist)))
            hits.append(
                {
                    "chunk_id": cid,
                    "text": doc,
                    "metadata": meta,
                    "score": score,
                }
            )
        return hits

    def count(self) -> int:
        return int(self._collection.count())

    def reset(self) -> None:
        self._client.delete_collection(self._collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
