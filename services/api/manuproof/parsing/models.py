"""Typed structured extraction contract shared by PDF and DOCX parsers."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Box(BaseModel):
    x0: float
    top: float
    x1: float
    bottom: float


class SourceAnchor(BaseModel):
    id: str
    block_id: str
    start_offset: int
    end_offset: int
    quote: str
    page_index: int | None = None
    boxes: list[Box] = Field(default_factory=list)
    line_ids: list[str] = Field(default_factory=list)
    source_path: str | None = None
    run_indexes: list[int] = Field(default_factory=list)
    coordinate_system: str | None = None
    page_rotation: int | None = None
    page_width: float | None = None
    page_height: float | None = None


class TextSpan(BaseModel):
    id: str
    text: str
    start_offset: int
    end_offset: int
    box: Box | None = None
    font_name: str | None = None
    font_size: float | None = None
    bold: bool | None = None
    italic: bool | None = None
    source_path: str | None = None
    hyperlink: str | None = None


class TextLine(BaseModel):
    id: str
    text: str
    start_offset: int
    end_offset: int
    box: Box | None = None
    spans: list[TextSpan] = Field(default_factory=list)


class TextBlock(BaseModel):
    id: str
    kind: str
    original_text: str
    normalized_text: str
    normalization_map: list[int]
    source_path: str | None = None
    page_index: int | None = None
    column_index: int | None = None
    page_rotation: int | None = None
    page_width: float | None = None
    page_height: float | None = None
    heading_level: int | None = None
    box: Box | None = None
    lines: list[TextLine] = Field(default_factory=list)
    spans: list[TextSpan] = Field(default_factory=list)


class Page(BaseModel):
    index: int
    width: float
    height: float
    rotation: int
    coordinate_system: str = "top_left_points_rotation_applied"
    detected_columns: int = 1
    block_ids: list[str] = Field(default_factory=list)


class Section(BaseModel):
    id: str
    title: str
    kind: str
    level: int
    heading_block_id: str
    block_ids: list[str] = Field(default_factory=list)
    parent_id: str | None = None


class LocatedElement(BaseModel):
    id: str
    kind: str
    label: str | None = None
    block_id: str | None = None
    source_path: str | None = None
    page_index: int | None = None
    box: Box | None = None
    metadata: dict[str, str | int | float | None] = Field(default_factory=dict)


class Citation(BaseModel):
    id: str
    style: Literal["numeric", "author_year"]
    raw: str
    anchor: SourceAnchor
    reference_numbers: list[int] = Field(default_factory=list)
    reference_ids: list[str] = Field(default_factory=list)
    unresolved_markers: list[str] = Field(default_factory=list)


class BibliographyEntry(BaseModel):
    id: str
    raw: str
    number: int | None = None
    title: str | None = None
    authors: str | None = None
    year: int | None = None
    doi: str | None = None
    anchor: SourceAnchor
    block_ids: list[str] = Field(default_factory=list)


class ExtractionWarning(BaseModel):
    code: str
    message: str
    page_index: int | None = None
    source_path: str | None = None


class ExtractionQuality(BaseModel):
    text_characters: int = 0
    pages_without_text: int = 0
    words_without_boxes: int = 0
    detected_double_column_pages: int = 0
    requires_ocr: bool = False


class StructuredDocument(BaseModel):
    schema_version: str
    manuscript_id: UUID
    document_version_id: UUID
    source_sha256: str
    source_format: Literal["pdf", "docx"]
    parser_name: str
    parser_version: str
    metadata: dict[str, str | int | float | None] = Field(default_factory=dict)
    pages: list[Page] = Field(default_factory=list)
    blocks: list[TextBlock] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    figures: list[LocatedElement] = Field(default_factory=list)
    tables: list[LocatedElement] = Field(default_factory=list)
    equations: list[LocatedElement] = Field(default_factory=list)
    images: list[LocatedElement] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    bibliography: list[BibliographyEntry] = Field(default_factory=list)
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    quality: ExtractionQuality = Field(default_factory=ExtractionQuality)
    started_at: datetime
    completed_at: datetime
