"""OOXML-aware DOCX extraction with stable structural paths and run offsets."""

import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID
from xml.etree.ElementTree import Element

from defusedxml.ElementTree import fromstring

from manuproof.parsing import PARSER_VERSION, SCHEMA_VERSION
from manuproof.parsing.figures_tables import extract_captions, reconcile_docx_tables
from manuproof.parsing.models import (
    ExtractionQuality,
    ExtractionWarning,
    LocatedElement,
    StructuredDocument,
    TextBlock,
    TextSpan,
)
from manuproof.parsing.normalize import normalize_with_map

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DC = "{http://purl.org/dc/elements/1.1/}"


def _metadata(archive: zipfile.ZipFile) -> dict[str, str]:
    if "docProps/core.xml" not in archive.namelist():
        return {}
    root = fromstring(archive.read("docProps/core.xml"))
    wanted = {CP + "keywords": "keywords", CP + "lastModifiedBy": "last_modified_by", DC + "title": "title", DC + "creator": "creator", DC + "subject": "subject", DC + "description": "description"}
    return {label: (root.findtext(tag) or "")[:500] for tag, label in wanted.items() if root.findtext(tag)}


def _relationships(archive: zipfile.ZipFile, part: str) -> dict[str, str]:
    path = Path(part)
    rels = str(path.parent / "_rels" / f"{path.name}.rels").replace("\\", "/")
    if rels not in archive.namelist():
        return {}
    root = fromstring(archive.read(rels))
    return {item.get("Id", ""): item.get("Target", "") for item in root.findall(PR + "Relationship")}


def _run_text(run: Element) -> str:
    value = ""
    for item in run.iter():
        if item.tag == W + "t":
            value += item.text or ""
        elif item.tag == W + "tab":
            value += "\t"
        elif item.tag in {W + "br", W + "cr"}:
            value += "\n"
    return value


def _format(run: Element) -> dict:
    props = run.find(W + "rPr")
    if props is None:
        return {}
    fonts = props.find(W + "rFonts")
    size = props.find(W + "sz")
    bold = props.find(W + "b")
    italic = props.find(W + "i")
    result = {}
    if fonts is not None:
        result["font_name"] = fonts.get(W + "ascii") or fonts.get(W + "hAnsi")
    if size is not None and size.get(W + "val", "").isdigit():
        result["font_size"] = int(size.get(W + "val")) / 2
    if bold is not None:
        result["bold"] = bold.get(W + "val", "1") not in {"0", "false", "off"}
    if italic is not None:
        result["italic"] = italic.get(W + "val", "1") not in {"0", "false", "off"}
    return result


def _paragraph(
    element: Element, path: str, relationships: dict[str, str],
    images: list[LocatedElement], equations: list[LocatedElement], warnings: list[ExtractionWarning],
    archive: zipfile.ZipFile, kind: str = "paragraph",
) -> TextBlock:
    text = ""
    spans: list[TextSpan] = []
    runs: list[tuple[Element, str | None]] = []
    for child in element:
        if child.tag == W + "r":
            runs.append((child, None))
        elif child.tag == W + "hyperlink":
            target = relationships.get(child.get(R + "id", ""))
            runs.extend((run, target) for run in child.iter(W + "r"))
        elif child.tag == W + "sdt":
            warnings.append(ExtractionWarning(code="unsupported_content_control", message="A content control may not be fully represented.", source_path=path))
            runs.extend((run, None) for run in child.iter(W + "r"))
    for index, (run, hyperlink) in enumerate(runs):
        value = _run_text(run)
        if value:
            start = len(text)
            text += value
            spans.append(TextSpan(
                id=f"{path}/r{index + 1}", text=value, start_offset=start, end_offset=len(text),
                source_path=f"{path}/r{index + 1}", hyperlink=hyperlink, **_format(run),
            ))
        for blip in run.iter(A + "blip"):
            target = relationships.get(blip.get(R + "embed", ""), "")
            media = target.lstrip("/").replace("../", "")
            if not media.startswith("word/"):
                media = f"word/{media}"
            extent = next(iter(run.iter(WP + "extent")), None)
            image_metadata: dict[str, str | int | float | None] = {"media_name": Path(media).name}
            if media in archive.namelist():
                image_metadata["size_bytes"] = archive.getinfo(media).file_size
            if extent is not None:
                image_metadata["width_emu"] = int(extent.get("cx", "0"))
                image_metadata["height_emu"] = int(extent.get("cy", "0"))
            images.append(LocatedElement(
                id=f"image_{len(images) + 1}", kind="embedded_image", block_id=path,
                source_path=f"{path}/r{index + 1}", metadata=image_metadata,
            ))
    for index, math in enumerate(element.iter(M + "oMath"), start=1):
        math_text = "".join(node.text or "" for node in math.iter(M + "t"))
        if math_text:
            start = len(text)
            text += math_text
            spans.append(TextSpan(
                id=f"{path}/math{index}", text=math_text, start_offset=start,
                end_offset=len(text), source_path=f"{path}/math{index}",
            ))
        equations.append(LocatedElement(
            id=f"equation_{len(equations) + 1}", kind="omml_equation",
            block_id=path, source_path=f"{path}/math{index}",
            metadata={"text": math_text[:500]},
        ))
    style = element.find(f"{W}pPr/{W}pStyle")
    outline = element.find(f"{W}pPr/{W}outlineLvl")
    style_name = style.get(W + "val", "") if style is not None else ""
    level = None
    heading = re.search(r"heading\s*([1-9])", style_name, re.IGNORECASE)
    if heading:
        level = int(heading.group(1))
    elif outline is not None and outline.get(W + "val", "").isdigit():
        level = int(outline.get(W + "val")) + 1
    if style_name.lower() == "title":
        kind = "title"
    elif level is not None:
        kind = "heading"
    normalized, mapping = normalize_with_map(text)
    return TextBlock(
        id=path, kind=kind, original_text=text, normalized_text=normalized,
        normalization_map=mapping, source_path=path, heading_level=level, spans=spans,
    )


class DocxParser:
    name = "python-docx+ooxml"
    version = PARSER_VERSION

    def parse(self, source: Path, manuscript_id: str, version_id: str, sha256: str) -> StructuredDocument:
        started = datetime.now(UTC)
        blocks: list[TextBlock] = []
        images: list[LocatedElement] = []
        equations: list[LocatedElement] = []
        tables: list[LocatedElement] = []
        warnings: list[ExtractionWarning] = []
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            metadata = _metadata(archive)
            document = fromstring(archive.read("word/document.xml"))
            body = document.find(W + "body")
            relationships = _relationships(archive, "word/document.xml")
            if body is None:
                raise ValueError("DOCX body is missing")
            for child_index, child in enumerate(body, start=1):
                if child.tag == W + "p":
                    block = _paragraph(child, f"body/p{child_index}", relationships, images, equations, warnings, archive)
                    if block.original_text or block.kind in {"heading", "title"}:
                        blocks.append(block)
                elif child.tag == W + "tbl":
                    rows = child.findall(W + "tr")
                    table_path = f"body/t{child_index}"
                    tables.append(LocatedElement(id=f"table_{len(tables) + 1}", kind="ooxml_table", source_path=table_path, metadata={"rows": len(rows), "columns": max((len(row.findall(W + 'tc')) for row in rows), default=0)}))
                    for row_index, row in enumerate(rows, start=1):
                        for cell_index, cell in enumerate(row.findall(W + "tc"), start=1):
                            for paragraph_index, paragraph in enumerate(cell.findall(W + "p"), start=1):
                                block = _paragraph(paragraph, f"{table_path}/r{row_index}/c{cell_index}/p{paragraph_index}", relationships, images, equations, warnings, archive, kind="table_cell")
                                if block.original_text:
                                    blocks.append(block)
                elif child.tag not in {W + "sectPr"}:
                    warnings.append(ExtractionWarning(code="unsupported_body_element", message="An OOXML body element is not represented as editable text.", source_path=f"body/element{child_index}"))
            for part, kind in (("footnotes", "footnote"), ("endnotes", "endnote")):
                path = f"word/{part}.xml"
                if path not in names:
                    continue
                root = fromstring(archive.read(path))
                rels = _relationships(archive, path)
                for note in root:
                    note_id = note.get(W + "id", "unknown")
                    if note_id.startswith("-"):
                        continue
                    for index, paragraph in enumerate(note.findall(W + "p"), start=1):
                        block = _paragraph(paragraph, f"{part}/note{note_id}/p{index}", rels, images, equations, warnings, archive, kind=kind)
                        if block.original_text:
                            blocks.append(block)
            for kind in ("header", "footer"):
                for path in sorted(name for name in names if re.fullmatch(rf"word/{kind}\d+\.xml", name)):
                    root = fromstring(archive.read(path))
                    rels = _relationships(archive, path)
                    for index, paragraph in enumerate(root.findall(W + "p"), start=1):
                        block = _paragraph(paragraph, f"{Path(path).stem}/p{index}", rels, images, equations, warnings, archive, kind=kind)
                        if block.original_text:
                            blocks.append(block)
            if any(name.endswith(".xml") and "charts/" in name for name in names):
                warnings.append(ExtractionWarning(code="unsupported_chart", message="Embedded chart data is preserved in the original but not parsed."))
        figures, captions = extract_captions(blocks)
        tables = reconcile_docx_tables(tables, captions)
        quality = ExtractionQuality(text_characters=sum(len(block.original_text) for block in blocks))
        return StructuredDocument(
            schema_version=SCHEMA_VERSION, manuscript_id=UUID(manuscript_id), document_version_id=UUID(version_id),
            source_sha256=sha256, source_format="docx", parser_name=self.name, parser_version=self.version,
            metadata=metadata, blocks=blocks, figures=figures, tables=tables, equations=equations,
            images=images, quality=quality, warnings=warnings, started_at=started, completed_at=datetime.now(UTC),
        )
