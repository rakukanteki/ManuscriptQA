"""Version-specific parser selection, enrichment, and invariant checks."""

import hashlib
from pathlib import Path

from manuproof.parsing.bibliography import extract_bibliography
from manuproof.parsing.citations import extract_citations
from manuproof.parsing.docx import DocxParser
from manuproof.parsing.equations import detect_pdf_equations
from manuproof.parsing.models import StructuredDocument
from manuproof.parsing.pdf import PdfParser
from manuproof.parsing.structure import build_sections
from manuproof.parsing.validate import validate_document

PARSERS = {"pdf": PdfParser(), "docx": DocxParser()}


def source_checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_document(source: Path, file_format: str, manuscript_id: str, version_id: str, sha256: str) -> StructuredDocument:
    if file_format not in PARSERS:
        raise ValueError("Unsupported parser format")
    if source_checksum(source) != sha256:
        raise ValueError("Stored original checksum does not match document version")
    document = PARSERS[file_format].parse(source, manuscript_id, version_id, sha256)
    if source_checksum(source) != sha256:
        raise ValueError("Stored original checksum changed during parsing")
    document.sections = build_sections(document.blocks)
    document.bibliography = extract_bibliography(document.blocks, document.sections)
    document.citations = extract_citations(document.blocks, document.sections, document.bibliography)
    if file_format == "pdf":
        document.equations = detect_pdf_equations(document.blocks)
    validate_document(document)
    return document
