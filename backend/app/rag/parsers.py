"""Document parsers for PDF (PyMuPDF + OCR fallback), DOCX, TXT, MD, and CSV."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document as DocxDocument

from app.core.logging import get_logger

logger = get_logger("optimind.rag.parsers")


@dataclass
class ParsedSection:
    label: str
    text: str


@dataclass
class ParsedDocument:
    sections: list[ParsedSection]
    extraction_method: str  # "text" | "ocr" | "hybrid_ocr"


def _ocr_pixmap_bytes(png_bytes: bytes) -> str:
    """Attempt local OCR on a rendered PDF page using RapidOCR if installed."""
    try:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
        result, _ = engine(png_bytes)
        if not result:
            return ""
        return "\n".join(line[1] for line in result if len(line) >= 2)
    except Exception as exc:
        logger.warning("OCR fallback failed or unavailable: %s", exc)
        return ""


def parse_document_file(file_path: Path) -> ParsedDocument:
    """Extract text sections from PDF, DOCX, TXT, MD, or CSV files."""
    suffix = file_path.suffix.lower()
    sections: list[ParsedSection] = []

    if suffix == ".pdf":
        used_ocr = False
        used_text = False
        with fitz.open(file_path) as doc:
            for page_idx, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    used_text = True
                    sections.append(ParsedSection(label=f"Page {page_idx}", text=txt))
                else:
                    pix = page.get_pixmap(dpi=200)
                    ocr_txt = _ocr_pixmap_bytes(pix.tobytes("png")).strip()
                    if ocr_txt:
                        used_ocr = True
                        sections.append(ParsedSection(label=f"Page {page_idx} (OCR)", text=ocr_txt))
        method = "hybrid_ocr" if (used_ocr and used_text) else ("ocr" if used_ocr else "text")
        return ParsedDocument(sections=sections, extraction_method=method)

    if suffix == ".docx":
        doc = DocxDocument(str(file_path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        if paragraphs:
            sections.append(ParsedSection(label="Document Body", text="\n".join(paragraphs)))
        for t_idx, table in enumerate(doc.tables, start=1):
            rows_txt = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
            if rows_txt:
                sections.append(ParsedSection(label=f"Table {t_idx}", text="\n".join(rows_txt)))
        return ParsedDocument(sections=sections, extraction_method="text")

    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(f)
            lines = []
            for idx, row in enumerate(reader, start=1):
                formatted = "; ".join(f"{k}: {v}" for k, v in row.items())
                lines.append(f"Row {idx}: {formatted}")
        if lines:
            sections.append(ParsedSection(label="CSV Table", text="\n".join(lines)))
        return ParsedDocument(sections=sections, extraction_method="text")

    if suffix in {".txt", ".md"}:
        content = file_path.read_text(encoding="utf-8", errors="replace").strip()
        if content:
            sections.append(ParsedSection(label="Full Text", text=content))
        return ParsedDocument(sections=sections, extraction_method="text")

    raise ValueError(f"Unsupported document format: '{suffix}'. Supported: .pdf, .docx, .txt, .md, .csv")
