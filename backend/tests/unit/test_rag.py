"""Stage 5 tests: parsers, ingestion, semantic retrieval, citations, and version conflicts."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app
from app.rag.chunker import chunk_parsed_document
from app.rag.embeddings import HashingEmbeddingProvider, get_embedding_provider
from app.rag.ingestion import ingest_synthetic_documents
from app.rag.parsers import parse_document_file
from app.rag.retriever import retrieve_documents
from app.rag.vector_store import LocalChromaVectorStore
from app.schemas.knowledge import DocumentMetadata, RetrievalRequest

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCS_DIR = REPO_ROOT / "data" / "documents"


def _write_pdf(path: Path, text: str) -> None:
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    document.save(path)
    document.close()


def _write_docx(path: Path, text: str) -> None:
    from docx import Document

    document = Document()
    document.add_paragraph(text)
    document.save(path)


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'rag.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def hashing_backend(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("EMBEDDING_BACKEND", "hashing")
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    get_settings.cache_clear()
    get_embedding_provider.cache_clear()
    yield
    get_embedding_provider.cache_clear()
    get_settings.cache_clear()


def test_parsers_cover_txt_csv_pdf_and_docx(tmp_path: Path) -> None:
    txt = parse_document_file(DOCS_DIR / "SOP_01_Cold_Chain_Storage_v2.txt")
    assert "2 and 8 Celsius" in txt.sections[0].text
    assert txt.extraction_method == "text"

    csv_doc = parse_document_file(DOCS_DIR / "SOP_05_Distribution_Order_Priority.csv")
    assert "CRITICAL" in csv_doc.sections[0].text

    pdf_path = tmp_path / "hold.pdf"
    _write_pdf(pdf_path, "SYNTHETIC quality hold. Quarantine temperature excursions above 8 Celsius.")
    pdf_doc = parse_document_file(pdf_path)
    assert "Quarantine" in pdf_doc.sections[0].text

    docx_path = tmp_path / "recv.docx"
    _write_docx(docx_path, "SYNTHETIC receiving rule. Inspect cold-chain seals before putaway.")
    docx_doc = parse_document_file(docx_path)
    assert "putaway" in docx_doc.sections[0].text


def test_chunker_preserves_citation_metadata() -> None:
    parsed = parse_document_file(DOCS_DIR / "SOP_02_Procurement_Supplier_Policy.txt")
    meta = DocumentMetadata(
        document_id="DOC-POL-PROC-V1",
        doc_family="POL-PROCUREMENT",
        filename="SOP_02_Procurement_Supplier_Policy.txt",
        doc_type="SUPPLIER_POLICY",
        domain="procurement",
        version="1.0",
        upload_date="2026-11-27",
        source="Simulated KPH Procurement Guidelines",
    )
    chunks = chunk_parsed_document(parsed, meta, chunk_size=400, overlap=40)
    assert chunks
    assert chunks[0].chunk_id.startswith("DOC-POL-PROC-V1::")
    assert chunks[0].metadata["source"] == "Simulated KPH Procurement Guidelines"
    assert chunks[0].metadata["is_simulated"] == "True"


def test_retrieval_cites_sources_and_flags_superseded_version(
    db_session: Session,
    tmp_path: Path,
    hashing_backend: None,
) -> None:
    store = LocalChromaVectorStore(persist_dir=tmp_path / "chroma-unit", collection_name="rag_unit")
    embedder = HashingEmbeddingProvider()

    empty = retrieve_documents(
        RetrievalRequest(query="cold chain insulin storage"),
        store=store,
        embedder=embedder,
    )
    assert empty.is_grounded is False
    assert empty.results == []

    records = ingest_synthetic_documents(
        db_session,
        DOCS_DIR,
        store=store,
        embedder=embedder,
        reset_existing=True,
    )
    assert len(records) == 8
    assert all(record.is_simulated for record in records)

    cold = retrieve_documents(
        RetrievalRequest(
            query="active cold chain storage temperature for insulin",
            top_k=6,
            score_threshold=0.05,
        ),
        store=store,
        embedder=embedder,
    )
    assert cold.is_grounded is True
    assert cold.results
    assert all(chunk.source and chunk.document_id and chunk.version for chunk in cold.results)
    families = {chunk.doc_family for chunk in cold.results}
    assert "SOP-COLD-CHAIN" in families
    assert cold.version_conflicts
    assert "SOP-COLD-CHAIN" in {item.doc_family for item in cold.version_conflicts}
    joined = " ".join(chunk.text for chunk in cold.results)
    assert "2 and 8 Celsius" in joined
    assert "SUPERSEDED" in joined

    procurement = retrieve_documents(
        RetrievalRequest(
            query="Supplier A SUP-001 lead time minimum order quantity purchasing budget",
            top_k=3,
            score_threshold=0.05,
            domain="procurement",
        ),
        store=store,
        embedder=embedder,
    )
    assert procurement.results
    assert all(chunk.domain == "procurement" for chunk in procurement.results)
    assert any("SUP-001" in chunk.text for chunk in procurement.results)

    weak = retrieve_documents(
        RetrievalRequest(
            query="unrelated orbital telescope calibration procedure",
            top_k=3,
            score_threshold=0.95,
        ),
        store=store,
        embedder=embedder,
    )
    assert weak.is_grounded is False


def test_knowledge_api_ingest_and_retrieve(
    tmp_path: Path,
    hashing_backend: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma-api"))
    get_settings.cache_clear()

    engine = create_engine(
        f"sqlite:///{tmp_path / 'rag_api.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        empty = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "cold chain", "score_threshold": 0.05},
        )
        assert empty.status_code == 200
        assert empty.json()["is_grounded"] is False

        ingested = client.post("/api/v1/knowledge/ingest/synthetic")
        assert ingested.status_code == 200
        body = ingested.json()
        assert len(body) == 8
        assert body[0]["is_simulated"] is True

        listed = client.get("/api/v1/knowledge/documents")
        assert listed.status_code == 200
        assert len(listed.json()) == 8

        found = client.post(
            "/api/v1/knowledge/retrieve",
            json={
                "query": "FEFO shelf life expired batch allocation",
                "top_k": 3,
                "score_threshold": 0.05,
                "domain": "inventory",
            },
        )
        assert found.status_code == 200
        payload = found.json()
        assert payload["is_grounded"] is True
        assert payload["results"][0]["document_id"]
        assert payload["results"][0]["requires_validation"] is True
        joined = " ".join(item["text"] for item in payload["results"]).lower()
        assert "fefo" in joined or "shelf" in joined
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_uploaded_zip_docx_is_a_real_office_file() -> None:
    """Guard the committed receiving SOP so ingestion does not depend on a generator step."""
    path = DOCS_DIR / "SOP_06_Warehouse_Receiving.docx"
    assert path.exists()
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "cold-chain" in xml
    assert (DOCS_DIR / "SOP_07_Quality_Hold.pdf").exists()
