"""Metadata-preserving text chunker."""

from __future__ import annotations

from dataclasses import dataclass

from app.rag.parsers import ParsedDocument
from app.schemas.knowledge import DocumentMetadata


@dataclass
class DocumentChunk:
    chunk_id: str
    text: str
    page_or_section: str
    metadata: dict


def chunk_parsed_document(
    parsed: ParsedDocument,
    meta: DocumentMetadata,
    chunk_size: int = 650,
    overlap: int = 100,
) -> list[DocumentChunk]:
    """Split parsed document sections into overlapping chunks preserving provenance metadata."""
    chunks: list[DocumentChunk] = []
    chunk_counter = 0

    for section in parsed.sections:
        paragraphs = [p.strip() for p in section.text.split("\n\n") if p.strip()]
        if not paragraphs:
            paragraphs = [section.text.strip()]

        buffer = ""
        for para in paragraphs:
            if len(buffer) + len(para) + 2 <= chunk_size:
                buffer = f"{buffer}\n\n{para}".strip()
            else:
                if buffer:
                    chunks.append(
                        _make_chunk(meta, section.label, chunk_counter, buffer)
                    )
                    chunk_counter += 1
                    tail = buffer[-overlap:] if overlap > 0 else ""
                    buffer = f"{tail}\n{para}".strip()
                else:
                    # Paragraph exceeds chunk_size; slice with overlap
                    start = 0
                    while start < len(para):
                        end = min(len(para), start + chunk_size)
                        chunks.append(
                            _make_chunk(meta, section.label, chunk_counter, para[start:end])
                        )
                        chunk_counter += 1
                        if end == len(para):
                            break
                        start = max(0, end - overlap)
                    buffer = ""

        if buffer:
            chunks.append(_make_chunk(meta, section.label, chunk_counter, buffer))
            chunk_counter += 1

    return chunks


def _make_chunk(meta: DocumentMetadata, section_label: str, idx: int, text: str) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=f"{meta.document_id}::c{idx:04d}",
        text=text,
        page_or_section=section_label,
        metadata={
            "document_id": meta.document_id,
            "doc_family": meta.doc_family,
            "filename": meta.filename,
            "doc_type": meta.doc_type,
            "domain": meta.domain,
            "version": meta.version,
            "upload_date": meta.upload_date,
            "source": meta.source,
            "access_permissions": meta.access_permissions,
            "page_or_section": section_label,
            "is_simulated": str(meta.is_simulated),
        },
    )
