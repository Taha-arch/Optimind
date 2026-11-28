"""End-to-end document ingestion pipeline for KPH OptiMind."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.knowledge import DocumentRecord
from app.rag.chunker import chunk_parsed_document
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.parsers import parse_document_file
from app.rag.vector_store import LocalChromaVectorStore
from app.schemas.knowledge import DocumentMetadata

logger = get_logger("optimind.rag.ingestion")

# Manifest of synthetic operational procedures in data/documents/
SYNTHETIC_DOCUMENTS_MANIFEST: list[dict] = [
    {
        "document_id": "DOC-SOP-COLD-V1",
        "doc_family": "SOP-COLD-CHAIN",
        "filename": "SOP_01_Cold_Chain_Storage_v1.txt",
        "doc_type": "SOP",
        "domain": "inventory",
        "version": "1.0",
        "source": "Simulated KPH QA Archive (Superseded)",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-SOP-COLD-V2",
        "doc_family": "SOP-COLD-CHAIN",
        "filename": "SOP_01_Cold_Chain_Storage_v2.txt",
        "doc_type": "SOP",
        "domain": "inventory",
        "version": "2.0",
        "source": "Simulated KPH QA Manual (Active)",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-POL-PROC-V1",
        "doc_family": "POL-PROCUREMENT",
        "filename": "SOP_02_Procurement_Supplier_Policy.txt",
        "doc_type": "SUPPLIER_POLICY",
        "domain": "procurement",
        "version": "1.0",
        "source": "Simulated KPH Procurement Guidelines",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-SOP-PROD-V1",
        "doc_family": "SOP-PRODUCTION",
        "filename": "SOP_03_Production_Line_GMP_Changeover.txt",
        "doc_type": "SOP",
        "domain": "production",
        "version": "1.0",
        "source": "Simulated KPH Manufacturing SOP",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-SPEC-FEFO-V1",
        "doc_family": "SPEC-SHELF-LIFE",
        "filename": "SPEC_04_Product_Shelf_Life_and_FEFO.txt",
        "doc_type": "PRODUCT_SPEC",
        "domain": "inventory",
        "version": "1.0",
        "source": "Simulated KPH Product Quality Spec",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-POL-ORD-V1",
        "doc_family": "POL-FULFILLMENT",
        "filename": "SOP_05_Distribution_Order_Priority.csv",
        "doc_type": "STORAGE_RULE",
        "domain": "distribution",
        "version": "1.0",
        "source": "Simulated KPH Distribution SLA Table",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-SOP-RECV-V1",
        "doc_family": "SOP-RECEIVING",
        "filename": "SOP_06_Warehouse_Receiving.docx",
        "doc_type": "SOP",
        "domain": "inventory",
        "version": "1.0",
        "source": "Simulated KPH Warehouse SOP",
        "access_permissions": "INTERNAL_OPS",
    },
    {
        "document_id": "DOC-SOP-QA-V1",
        "doc_family": "SOP-QA-HOLD",
        "filename": "SOP_07_Quality_Hold.pdf",
        "doc_type": "SOP",
        "domain": "quality",
        "version": "1.0",
        "source": "Simulated KPH Quality SOP",
        "access_permissions": "INTERNAL_OPS",
    },
]


def ingest_document_file(
    db: Session,
    file_path: Path,
    meta: DocumentMetadata,
    store: LocalChromaVectorStore | None = None,
    embedder: EmbeddingProvider | None = None,
) -> DocumentRecord:
    """Parse, chunk, embed, vector-store, and register a single operational document."""
    vector_store = store or LocalChromaVectorStore()
    emb_provider = embedder or get_embedding_provider()

    raw_bytes = file_path.read_bytes()
    checksum = hashlib.sha256(raw_bytes).hexdigest()

    parsed = parse_document_file(file_path)
    chunks = chunk_parsed_document(parsed, meta)
    embeddings = emb_provider.embed_passages([c.text for c in chunks])
    vector_store.upsert_chunks(chunks, embeddings)

    existing = db.scalar(
        select(DocumentRecord).where(DocumentRecord.document_id == meta.document_id)
    )
    if existing is not None:
        existing.chunk_count = len(chunks)
        existing.checksum = checksum
        existing.extraction_method = parsed.extraction_method
        existing.version = meta.version
        db.commit()
        db.refresh(existing)
        return existing

    record = DocumentRecord(
        document_id=meta.document_id,
        doc_family=meta.doc_family,
        filename=meta.filename,
        doc_type=meta.doc_type,
        domain=meta.domain,
        version=meta.version,
        upload_date=date.fromisoformat(meta.upload_date),
        source=meta.source,
        access_permissions=meta.access_permissions,
        chunk_count=len(chunks),
        checksum=checksum,
        extraction_method=parsed.extraction_method,
        is_simulated=meta.is_simulated,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    logger.info("Ingested document %s (%d chunks)", meta.document_id, len(chunks))
    return record


def ingest_synthetic_documents(
    db: Session,
    docs_dir: Path,
    store: LocalChromaVectorStore | None = None,
    embedder: EmbeddingProvider | None = None,
    reset_existing: bool = True,
) -> list[DocumentRecord]:
    """Ingest all synthetic operational SOPs and policies from data/documents/."""
    vector_store = store or LocalChromaVectorStore()
    emb_provider = embedder or get_embedding_provider()

    if reset_existing:
        vector_store.reset()
        db.execute(delete(DocumentRecord))
        db.commit()

    records: list[DocumentRecord] = []
    today_iso = date.today().isoformat()
    for entry in SYNTHETIC_DOCUMENTS_MANIFEST:
        fpath = docs_dir / entry["filename"]
        if not fpath.exists():
            logger.warning("Missing synthetic document file: %s", fpath)
            continue
        meta = DocumentMetadata(
            document_id=entry["document_id"],
            doc_family=entry["doc_family"],
            filename=entry["filename"],
            doc_type=entry["doc_type"],
            domain=entry["domain"],
            version=entry["version"],
            upload_date=today_iso,
            source=entry["source"],
            access_permissions=entry["access_permissions"],
            is_simulated=True,
        )
        records.append(ingest_document_file(db, fpath, meta, store=vector_store, embedder=emb_provider))
    return records
