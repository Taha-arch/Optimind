"""Pydantic schemas for RAG document ingestion and retrieval."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentMetadata(BaseModel):
    document_id: str
    doc_family: str
    filename: str
    doc_type: str
    domain: str
    version: str
    upload_date: str
    source: str
    access_permissions: str = "INTERNAL_OPS"
    is_simulated: bool = True


class DocumentRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    document_id: str
    doc_family: str
    filename: str
    doc_type: str
    domain: str
    version: str
    upload_date: date
    source: str
    access_permissions: str
    chunk_count: int
    checksum: str
    extraction_method: str
    is_simulated: bool
    created_at: datetime


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    doc_family: str
    filename: str
    doc_type: str
    domain: str
    version: str
    page_or_section: str
    score: float
    text: str
    source: str
    requires_validation: bool = True


class VersionConflictWarning(BaseModel):
    doc_family: str
    versions_found: list[str]
    document_ids: list[str]
    message: str


class RetrievalResponse(BaseModel):
    query: str
    results: list[RetrievedChunk] = Field(default_factory=list)
    version_conflicts: list[VersionConflictWarning] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_grounded: bool = True


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=2)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    domain: str | None = None
    doc_type: str | None = None
    version: str | None = None
    access_permissions: str | None = None
