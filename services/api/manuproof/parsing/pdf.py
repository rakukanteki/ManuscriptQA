"""Layout-aware PDF text and source-coordinate extraction with pdfplumber."""

import re
import statistics
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pdfplumber
from pypdf import PdfReader

from manuproof.parsing import PARSER_VERSION, SCHEMA_VERSION
from manuproof.parsing.anchors import union_box
from manuproof.parsing.figures_tables import detect_unlabeled_pdf_tables, extract_captions
from manuproof.parsing.models import (
    Box,
    ExtractionQuality,
    ExtractionWarning,
    LocatedElement,
    Page,
    StructuredDocument,
    TextBlock,
    TextLine,
    TextSpan,
)
from manuproof.parsing.normalize import normalize_with_map
from manuproof.parsing.structure import section_kind


def _box(item: dict) -> Box:
    return Box(x0=round(float(item["x0"]), 3), top=round(float(item["top"]), 3), x1=round(float(item["x1"]), 3), bottom=round(float(item["bottom"]), 3))


def _physical_lines(words: list[dict], page_index: int, width: float) -> list[tuple[list[dict], Box]]:
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda item: (round(item["top"] / 3), item["top"], item["x0"])):
        row = next((item for item in rows if abs(item[0]["top"] - word["top"]) <= 3), None)
        if row is None:
            row = []
            rows.append(row)
        row.append(word)
    lines: list[tuple[list[dict], Box]] = []
    for row in sorted(rows, key=lambda item: min(word["top"] for word in item)):
        group: list[dict] = []
        for word in sorted(row, key=lambda item: item["x0"]):
            if group and word["x0"] - group[-1]["x1"] > max(25, width * 0.055):
                lines.append((group, union_box([_box(item) for item in group])))
                group = []
            group.append(word)
        if group:
            lines.append((group, union_box([_box(item) for item in group])))
    return lines


def _ordered_lines(lines: list[tuple[list[dict], Box]], width: float, height: float) -> tuple[list[tuple[list[dict], Box, int | None]], int]:
    midpoint = width / 2
    candidates = [(words, box) for words, box in lines if height * 0.1 < box.top < height * 0.9 and box.x1 - box.x0 < width * 0.58]
    left = [(words, box) for words, box in candidates if box.x1 <= midpoint + width * 0.015]
    right = [(words, box) for words, box in candidates if box.x0 >= midpoint - width * 0.015]
    two_columns = len(left) >= 3 and len(right) >= 2 and len(left) + len(right) >= len(candidates) * 0.65
    if not two_columns:
        return [(words, box, None) for words, box in sorted(lines, key=lambda item: (item[1].top, item[1].x0))], 1
    body_top = min(box.top for _, box in left + right)
    body_bottom = max(box.bottom for _, box in left + right)
    before: list[tuple[list[dict], Box, int | None]] = []
    columns: list[list[tuple[list[dict], Box, int | None]]] = [[], []]
    after: list[tuple[list[dict], Box, int | None]] = []
    for words, box in lines:
        if body_top <= box.top and box.x0 < midpoint < box.x1:
            left_words = [word for word in words if (word["x0"] + word["x1"]) / 2 < midpoint]
            right_words = [word for word in words if (word["x0"] + word["x1"]) / 2 >= midpoint]
            gutter = right_words[0]["x0"] - left_words[-1]["x1"] if left_words and right_words else 0
            if left_words and right_words and gutter >= max(9, width * 0.015):
                columns[0].append((left_words, union_box([_box(word) for word in left_words]), 0))
                columns[1].append((right_words, union_box([_box(word) for word in right_words]), 1))
                continue
        if box.bottom < body_top or (box.x0 < midpoint < box.x1 and box.top <= body_top):
            before.append((words, box, None))
        elif box.top > body_bottom:
            after.append((words, box, None))
        elif box.x1 <= midpoint + width * 0.015:
            columns[0].append((words, box, 0))
        elif box.x0 >= midpoint - width * 0.015:
            columns[1].append((words, box, 1))
        else:
            # A true full-width line in the body is kept visible, but its order is uncertain.
            after.append((words, box, None))
    order = lambda item: (item[1].top, item[1].x0)
    return sorted(before, key=order) + sorted(columns[0], key=order) + sorted(columns[1], key=order) + sorted(after, key=order), 2


def _line(words: list[dict], page_index: int, ordinal: int) -> TextLine:
    text = ""
    spans: list[TextSpan] = []
    for index, word in enumerate(words):
        if index:
            text += " "
        start = len(text)
        text += word["text"]
        spans.append(TextSpan(
            id=f"p{page_index + 1}_l{ordinal}_w{index + 1}", text=word["text"],
            start_offset=start, end_offset=len(text), box=_box(word),
            font_name=word.get("fontname"), font_size=round(float(word["size"]), 2) if word.get("size") else None,
        ))
    return TextLine(id=f"p{page_index + 1}_l{ordinal}", text=text, start_offset=0, end_offset=len(text), box=union_box([span.box for span in spans if span.box]), spans=spans)


def _blocks_for_page(ordered: list[tuple[list[dict], Box, int | None]], page_index: int, width: float, height: float, rotation: int) -> list[TextBlock]:
    lines = [(_line(words, page_index, index), column) for index, (words, _, column) in enumerate(ordered, start=1)]
    groups: list[list[tuple[TextLine, int | None]]] = []
    for line, column in lines:
        if not groups:
            groups.append([(line, column)])
            continue
        previous, previous_column = groups[-1][-1]
        gap = line.box.top - previous.box.bottom
        same_column = column == previous_column
        aligned = abs(line.box.x0 - groups[-1][0][0].box.x0) <= 18
        near = -2 <= gap <= max(6, (previous.box.bottom - previous.box.top) * 0.9)
        heading_boundary = section_kind(line.text) != "other" or section_kind(previous.text) != "other"
        if same_column and aligned and near and not heading_boundary and len(groups[-1]) < 20:
            groups[-1].append((line, column))
        else:
            groups.append([(line, column)])
    blocks: list[TextBlock] = []
    for index, group in enumerate(groups, start=1):
        text = ""
        block_lines: list[TextLine] = []
        for line, _ in group:
            if text:
                text += "\n"
            offset = len(text)
            line.start_offset += offset
            line.end_offset += offset
            for span in line.spans:
                span.start_offset += offset
                span.end_offset += offset
            text += line.text
            block_lines.append(line)
        normalized, mapping = normalize_with_map(text)
        box = union_box([line.box for line in block_lines if line.box])
        blocks.append(TextBlock(
            id=f"p{page_index + 1}_b{index}", kind="paragraph", original_text=text,
            normalized_text=normalized, normalization_map=mapping, page_index=page_index,
            column_index=group[0][1], page_rotation=rotation, page_width=width, page_height=height,
            box=box, lines=block_lines,
        ))
    return blocks


def _classify_blocks(blocks: list[TextBlock], page_height: float, body_font: float, first_page: bool) -> None:
    for block in blocks:
        if not block.box:
            continue
        font_sizes = [span.font_size for line in block.lines for span in line.spans if span.font_size]
        largest = max(font_sizes, default=body_font)
        bold = any("bold" in (span.font_name or "").lower() for line in block.lines for span in line.spans)
        content = block.original_text.strip()
        if first_page and block.box.top < page_height * 0.27 and largest >= body_font * 1.3 and len(content) <= 300:
            block.kind = "title"
        elif len(content) <= 130 and (section_kind(content) != "other" or (bold and largest >= body_font * 1.05)):
            block.kind = "heading"
            numbered = re.match(r"^\s*\d+(?:\.\d+)+", content)
            block.heading_level = numbered.group().count(".") + 1 if numbered else 1
        elif block.box.top < page_height * 0.055:
            block.kind = "header"
        elif block.box.bottom > page_height * 0.945:
            block.kind = "page_number" if content.isdigit() else "footer"


class PdfParser:
    name = "pdfplumber+pypdf"
    version = PARSER_VERSION

    def parse(self, source: Path, manuscript_id: str, version_id: str, sha256: str) -> StructuredDocument:
        started = datetime.now(UTC)
        reader = PdfReader(str(source), strict=False)
        metadata = {str(key).lstrip("/").lower(): str(value)[:500] for key, value in (reader.metadata or {}).items() if value is not None}
        pages: list[Page] = []
        blocks: list[TextBlock] = []
        images: list[LocatedElement] = []
        table_regions: list[LocatedElement] = []
        warnings: list[ExtractionWarning] = []
        quality = ExtractionQuality()
        with pdfplumber.open(source) as pdf:
            for index, page in enumerate(pdf.pages):
                words = page.extract_words(x_tolerance=2, y_tolerance=3, extra_attrs=["fontname", "size"])
                physical = _physical_lines(words, index, page.width)
                ordered, columns = _ordered_lines(physical, page.width, page.height)
                page_blocks = _blocks_for_page(ordered, index, page.width, page.height, page.rotation or 0)
                font_sizes = [float(word["size"]) for word in words if word.get("size")]
                body_font = statistics.median(font_sizes) if font_sizes else 10
                _classify_blocks(page_blocks, page.height, body_font, index == 0)
                if not page_blocks:
                    quality.pages_without_text += 1
                    warnings.append(ExtractionWarning(code="page_without_text", message="No extractable text on this page; OCR may be needed.", page_index=index))
                if columns == 2:
                    quality.detected_double_column_pages += 1
                pages.append(Page(index=index, width=round(page.width, 3), height=round(page.height, 3), rotation=page.rotation or 0, detected_columns=columns, block_ids=[block.id for block in page_blocks]))
                blocks.extend(page_blocks)
                table_regions.extend(detect_unlabeled_pdf_tables(words, index, page.width, page.height))
                for image_index, item in enumerate(page.images, start=1):
                    images.append(LocatedElement(
                        id=f"p{index + 1}_image{image_index}", kind="embedded_image",
                        page_index=index, box=_box(item),
                        metadata={"name": str(item.get("name") or ""), "width": round(float(item.get("width") or 0), 3), "height": round(float(item.get("height") or 0), 3)},
                    ))
        quality.text_characters = sum(len(block.original_text) for block in blocks)
        quality.requires_ocr = not bool(quality.text_characters)
        if quality.requires_ocr:
            warnings.append(ExtractionWarning(code="ocr_required", message="The PDF has no extractable text; OCR is required before text analysis."))
        figures, tables = extract_captions(blocks)
        captioned_pages = {table.page_index for table in tables}
        tables.extend(region for region in table_regions if region.page_index not in captioned_pages)
        return StructuredDocument(
            schema_version=SCHEMA_VERSION, manuscript_id=UUID(manuscript_id), document_version_id=UUID(version_id),
            source_sha256=sha256, source_format="pdf", parser_name=self.name, parser_version=self.version,
            metadata=metadata, pages=pages, blocks=blocks, figures=figures, tables=tables, images=images,
            quality=quality, warnings=warnings, started_at=started, completed_at=datetime.now(UTC),
        )
