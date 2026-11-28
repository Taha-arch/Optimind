"""Knowledge-base ingestion and retrieval API."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.paths import get_data_directory
from app.models.knowledge import DocumentRecord
from app.rag.embeddings import get_embedding_provider
from app.rag.ingestion import ingest_document_file, ingest_synthetic_documents
from app.rag.retriever import retrieve_documents
from app.rag.vector_store import LocalChromaVectorStore
from app.schemas.knowledge import DocumentMetadata, DocumentRecordRead, RetrievalRequest, RetrievalResponse

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])

DEFAULT_DOCS_DIR = get_data_directory() / "documents"
UPLOAD_DIR = get_data_directory() / "uploads"


def _store() -> LocalChromaVectorStore:
    return LocalChromaVectorStore(persist_dir=get_settings().chroma_persist_dir)


@router.get("/documents", response_model=list[DocumentRecordRead])
def list_documents(db: Session = Depends(get_db)) -> list[DocumentRecord]:
    """List ingested operational documents and their provenance."""
    return list(db.scalars(select(DocumentRecord).order_by(DocumentRecord.document_id)).all())


@router.post("/ingest/synthetic", response_model=list[DocumentRecordRead])
def ingest_synthetic(db: Session = Depends(get_db)) -> list[DocumentRecord]:
    """Ingest the labeled synthetic SOP corpus. Does not call a cloud model."""
    if not DEFAULT_DOCS_DIR.exists():
        raise HTTPException(status_code=404, detail="Synthetic document directory not found.")
    try:
        return ingest_synthetic_documents(
            db,
            DEFAULT_DOCS_DIR,
            store=_store(),
            embedder=get_embedding_provider(),
            reset_existing=True,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/retrieve", response_model=RetrievalResponse)
def retrieve(req: RetrievalRequest) -> RetrievalResponse:
    """Semantic search with metadata filters, citations, and version-conflict warnings."""
    try:
        return retrieve_documents(req, store=_store(), embedder=get_embedding_provider())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/upload", response_model=DocumentRecordRead)
async def upload_document(
    file: UploadFile = File(...),
    document_id: str = Form(...),
    doc_family: str = Form(...),
    doc_type: str = Form(...),
    domain: str = Form(...),
    version: str = Form(...),
    source: str = Form(...),
    access_permissions: str = Form("INTERNAL_OPS"),
    db: Session = Depends(get_db),
) -> DocumentRecord:
    """Ingest one uploaded PDF, DOCX, TXT, MD, or CSV. Content is treated as untrusted data."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt", ".md", ".csv"}:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{suffix}'.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / f"{document_id}{suffix}"
    destination.write_bytes(await file.read())
    meta = DocumentMetadata(
        document_id=document_id,
        doc_family=doc_family,
        filename=file.filename or destination.name,
        doc_type=doc_type,
        domain=domain,
        version=version,
        upload_date=date.today().isoformat(),
        source=source,
        access_permissions=access_permissions,
        is_simulated=get_settings().simulated_mode,
    )
    try:
        return ingest_document_file(db, destination, meta, store=_store(), embedder=get_embedding_provider())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
