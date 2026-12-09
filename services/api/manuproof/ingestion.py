"""Bounded validation and basic canonical text extraction for original files."""

import hashlib
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from docx import Document
from docx.opc.exceptions import OpcError
from docx.table import Table
from fastapi import UploadFile
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)

from manuproof.config import Settings
from manuproof.errors import APIError

MIME_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/octet-stream"},
}
MAX_ZIP_MEMBERS = 1000
MAX_EXPANDED_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 200
HYPERLINK_RELATIONSHIP_TYPES = {
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
    "http://purl.oclc.org/ooxml/officeDocument/relationships/hyperlink",
}


@dataclass(frozen=True)
class StagedUpload:
    path: Path
    filename: str
    file_format: str
    size_bytes: int
    sha256: str


def clean_filename(filename: str | None) -> tuple[str, str]:
    if not filename:
        raise APIError(400, "missing_filename", "A filename is required")
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if not name or len(name) > 255:
        raise APIError(400, "invalid_filename", "The filename is invalid or too long")
    suffix = Path(name).suffix.lower().lstrip(".")
    if suffix not in MIME_TYPES:
        raise APIError(415, "unsupported_format", "Only PDF and DOCX files are supported")
    return name, suffix


async def stage_upload(upload: UploadFile, settings: Settings) -> StagedUpload:
    filename, file_format = clean_filename(upload.filename)
    if upload.content_type not in MIME_TYPES[file_format]:
        raise APIError(415, "content_type_mismatch", "The file content type does not match its extension")
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with NamedTemporaryFile(prefix="upload-", suffix=".tmp", dir=settings.storage_dir, delete=False) as handle:
            path = Path(handle.name)
            digest = hashlib.sha256()
            size = 0
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise APIError(413, "file_too_large", f"File exceeds the {settings.max_upload_bytes}-byte limit")
                handle.write(chunk)
                digest.update(chunk)
        if size == 0:
            raise APIError(400, "empty_file", "The uploaded file is empty")
        return StagedUpload(path, filename, file_format, size, digest.hexdigest())
    except BaseException:
        if path is not None:
            path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()


def parse_staged_file(staged: StagedUpload) -> dict:
    if staged.file_format == "pdf":
        return _parse_pdf(staged.path)
    return _parse_docx(staged.path)


def _safe_pdf_open_action(value: object) -> bool:
    """Allow an opening page destination, but no executable action chain."""
    if hasattr(value, "get_object"):
        value = value.get_object()
    if isinstance(value, (ArrayObject, NameObject, TextStringObject, ByteStringObject)):
        return True
    if not isinstance(value, DictionaryObject):
        return False
    if value.get("/S") != "/GoTo" or set(value) - {"/S", "/D", "/Type"}:
        return False
    destination = value.get("/D")
    if hasattr(destination, "get_object"):
        destination = destination.get_object()
    return isinstance(destination, (ArrayObject, NameObject, TextStringObject, ByteStringObject))


def _parse_pdf(path: Path) -> dict:
    with path.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise APIError(422, "invalid_signature", "The PDF signature is invalid")
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            raise APIError(422, "encrypted_pdf", "Encrypted PDFs are not supported")
        root = reader.trailer["/Root"]
        names = root.get("/Names")
        if hasattr(names, "get_object"):
            names = names.get_object()
        if root.get("/AA"):
            raise APIError(422, "active_pdf", "PDF document-level additional actions are not supported")
        if names and names.get("/JavaScript"):
            raise APIError(422, "active_pdf", "PDF JavaScript is not supported")
        if names and names.get("/EmbeddedFiles"):
            raise APIError(422, "active_pdf", "PDF embedded files are not supported")
        open_action = root.get("/OpenAction")
        if open_action is not None and not _safe_pdf_open_action(open_action):
            raise APIError(422, "active_pdf", "PDF opening actions other than an internal page destination are not supported")
        if not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
            raise APIError(422, "pdf_page_limit", f"PDF must have 1 to {MAX_PDF_PAGES} pages")
        blocks = []
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                blocks.append({"id": f"page_{index}", "kind": "pdf_page_text", "page": index, "text": text})
        return {
            "format": "pdf", "page_count": len(reader.pages), "blocks": blocks,
            "offset_unit": "unicode_code_points", "requires_ocr": not bool(blocks),
        }
    except APIError:
        raise
    except (PdfReadError, ValueError, TypeError, KeyError, OSError) as exc:
        raise APIError(422, "invalid_pdf", "The PDF could not be parsed") from exc


def _parse_docx(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > MAX_ZIP_MEMBERS:
                raise APIError(422, "docx_archive_limit", "The DOCX contains too many archive members")
            names = set()
            expanded = 0
            for member in members:
                name = member.filename.replace("\\", "/")
                parts = name.rstrip("/").split("/")
                if name.startswith("/") or any(part in ("", ".", "..") for part in parts) or ":" in parts[0]:
                    raise APIError(422, "unsafe_docx", "The DOCX contains an unsafe archive path")
                if name in names:
                    raise APIError(422, "unsafe_docx", "The DOCX contains duplicate archive members")
                names.add(name)
                if member.flag_bits & 1:
                    raise APIError(422, "encrypted_docx", "Encrypted DOCX archives are not supported")
                if member.create_system == 3 and (member.external_attr >> 16) & 0o170000 == 0o120000:
                    raise APIError(422, "unsafe_docx", "The DOCX contains a symbolic link")
                expanded += member.file_size
                if expanded > MAX_EXPANDED_BYTES or (member.file_size > 1024 * 1024 and member.file_size > 200 * max(member.compress_size, 1)):
                    raise APIError(422, "docx_archive_limit", "The DOCX expands beyond the safe processing limit")
                lower = name.lower()
                if "vbaproject" in lower or lower.startswith(("word/activex/", "word/embeddings/")):
                    raise APIError(422, "active_docx", "Macros and embedded executable content are not supported")
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(names):
                raise APIError(422, "invalid_docx", "Required DOCX parts are missing")
            for name in sorted(names):
                if name.endswith(".rels"):
                    xml = fromstring(archive.read(name))
                    for element in xml.iter():
                        if element.attrib.get("TargetMode", "").lower() != "external":
                            continue
                        target = element.attrib.get("Target", "")
                        parsed = urlsplit(target)
                        safe_web_link = parsed.scheme.lower() in {"https", "http"} and bool(parsed.hostname) and not parsed.username and not parsed.password
                        safe_mail_link = parsed.scheme.lower() == "mailto" and bool(parsed.path) and "@" in parsed.path
                        if element.attrib.get("Type") not in HYPERLINK_RELATIONSHIP_TYPES or not (safe_web_link or safe_mail_link):
                            raise APIError(422, "external_docx_link", "This DOCX contains an unsupported external relationship")
        document = Document(path)
        blocks = []
        table_number = 0
        for item in document.iter_inner_content():
            if isinstance(item, Table):
                table_number += 1
                for row_index, row in enumerate(item.rows):
                    for column_index, cell in enumerate(row.cells):
                        if cell.text.strip():
                            blocks.append({"id": f"table_{table_number}_r{row_index}_c{column_index}", "kind": "table_cell", "text": cell.text})
            elif item.text.strip():
                blocks.append({"id": f"p_{len(blocks) + 1}", "kind": "paragraph", "text": item.text})
        return {"format": "docx", "blocks": blocks, "offset_unit": "unicode_code_points"}
    except APIError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError, KeyError, OpcError, XMLSyntaxError, ParseError, DefusedXmlException) as exc:
        raise APIError(422, "invalid_docx", "The DOCX could not be parsed") from exc
