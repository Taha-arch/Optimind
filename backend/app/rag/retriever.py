"""Metadata-aware semantic retrieval, reranking, version-conflict detection, and citations."""

from __future__ import annotations

import re
from collections import defaultdict

from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.vector_store import LocalChromaVectorStore
from app.schemas.knowledge import (
    RetrievalRequest,
    RetrievalResponse,
    RetrievedChunk,
    VersionConflictWarning,
)


def _lexical_overlap_boost(query: str, text: str) -> float:
    q_tokens = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(re.findall(r"[a-z0-9]{3,}", text.lower()))
    overlap = len(q_tokens & t_tokens) / len(q_tokens)
    return 0.15 * overlap


def retrieve_documents(
    req: RetrievalRequest,
    store: LocalChromaVectorStore | None = None,
    embedder: EmbeddingProvider | None = None,
) -> RetrievalResponse:
    """Retrieve grounded passages with metadata filtering, reranking, and version conflict checks."""
    vector_store = store or LocalChromaVectorStore()
    if vector_store.count() == 0:
        return RetrievalResponse(
            query=req.query,
            results=[],
            warnings=["Knowledge base is empty. Ingest operational documents before querying."],
            is_grounded=False,
        )

    emb_provider = embedder or get_embedding_provider()
    q_vec = emb_provider.embed_query(req.query)

    filters: list[dict] = []
    if req.domain:
        filters.append({"domain": req.domain.lower()})
    if req.doc_type:
        filters.append({"doc_type": req.doc_type.upper()})
    if req.version:
        filters.append({"version": req.version})
    if req.access_permissions:
        filters.append({"access_permissions": req.access_permissions.upper()})

    where_clause: dict | None = None
    if len(filters) == 1:
        where_clause = filters[0]
    elif len(filters) > 1:
        where_clause = {"$and": filters}

    # Fetch slightly more candidates for optional lexical reranking
    raw_hits = vector_store.query(
        query_embedding=q_vec,
        top_k=min(20, req.top_k * 2),
        where=where_clause,
    )

    reranked: list[RetrievedChunk] = []
    for hit in raw_hits:
        meta = hit["metadata"]
        base_score = float(hit["score"])
        boosted = min(1.0, base_score + _lexical_overlap_boost(req.query, hit["text"]))
        if boosted < req.score_threshold:
            continue
        reranked.append(
            RetrievedChunk(
                chunk_id=hit["chunk_id"],
                document_id=str(meta.get("document_id", "")),
                doc_family=str(meta.get("doc_family", "")),
                filename=str(meta.get("filename", "")),
                doc_type=str(meta.get("doc_type", "")),
                domain=str(meta.get("domain", "")),
                version=str(meta.get("version", "")),
                page_or_section=str(meta.get("page_or_section", "")),
                score=round(boosted, 4),
                text=hit["text"],
                source=str(meta.get("source", "")),
                requires_validation=True,
            )
        )

    reranked.sort(key=lambda c: c.score, reverse=True)
    top_results = reranked[: req.top_k]

    if not top_results:
        return RetrievalResponse(
            query=req.query,
            results=[],
            warnings=[
                f"No document passages met the relevance threshold ({req.score_threshold:.2f}). Do not infer operational rules from weak matches."
            ],
            is_grounded=False,
        )

    # Detect conflicting document versions across retrieved chunks
    family_versions: dict[str, set[str]] = defaultdict(set)
    family_doc_ids: dict[str, set[str]] = defaultdict(set)
    for chunk in top_results:
        family_versions[chunk.doc_family].add(chunk.version)
        family_doc_ids[chunk.doc_family].add(chunk.document_id)

    conflicts: list[VersionConflictWarning] = []
    for fam, vers in family_versions.items():
        if len(vers) > 1:
            sorted_vers = sorted(vers)
            conflicts.append(
                VersionConflictWarning(
                    doc_family=fam,
                    versions_found=sorted_vers,
                    document_ids=sorted(family_doc_ids[fam]),
                    message=(
                        f"Conflicting versions detected for policy family '{fam}': "
                        f"versions {', '.join(sorted_vers)}. Verify latest approved version before applying constraints."
                    ),
                )
            )

    return RetrievalResponse(
        query=req.query,
        results=top_results,
        version_conflicts=conflicts,
        warnings=[c.message for c in conflicts],
        is_grounded=True,
    )
