"""Caption identification and conservative entity reconciliation."""

import re

from manuproof.parsing.models import Box, LocatedElement, TextBlock

CAPTION = re.compile(
    r"^\s*(?:(?P<supplementary>Supplementary)\s+)?"
    r"(?P<kind>Fig(?:ure)?\.?|Table)\s+"
    r"(?P<label>S?\d+[A-Za-z]?|[IVXLCDM]+)(?P<panel>\([a-z]\))?"
    r"(?P<punct>\s*[:.\-–])?(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
BODY_INDEX = re.compile(r"^body/[pt](\d+)(?:/|$)")


def _caption_match(text: str) -> re.Match | None:
    match = CAPTION.match(text.strip())
    if match is None:
        return None
    rest = match.group("rest").strip()
    # A bare label or punctuation introduces a caption. "Figure 1 shows ..." is a mention.
    if not match.group("punct") and rest and not (rest[:1].isupper() and rest == rest.upper()):
        return None
    return match


def _caption_text(blocks: list[TextBlock], index: int, match: re.Match) -> str:
    text = blocks[index].original_text.strip()
    if index + 1 >= len(blocks):
        return text
    following = blocks[index + 1]
    block = blocks[index]
    if following.page_index != block.page_index or _caption_match(following.original_text):
        return text
    if block.source_path and following.source_path:
        # DOCX captions are self-contained paragraphs unless explicitly styled otherwise.
        return text
    if block.box is None or following.box is None or following.column_index != block.column_index:
        return text
    gap = following.box.top - block.box.bottom
    if not -2 <= gap <= 35:
        return text
    continuation = following.original_text.strip()
    bare_label = not match.group("rest").strip()
    if bare_label and continuation and continuation[:1].isupper():
        return f"{text} {continuation}"
    if text and text[-1] not in ".!?" and continuation[:1].islower():
        return f"{text} {continuation}"
    return text


def extract_captions(blocks: list[TextBlock]) -> tuple[list[LocatedElement], list[LocatedElement]]:
    figures: dict[str, LocatedElement] = {}
    tables: dict[str, LocatedElement] = {}
    for index, block in enumerate(blocks):
        match = _caption_match(block.original_text)
        if match is None:
            continue
        is_table = match.group("kind").casefold() == "table"
        label = match.group("label").upper()
        if match.group("supplementary") and not label.startswith("S"):
            label = f"S{label}"
        target = tables if is_table else figures
        kind = "table" if is_table else "figure"
        block.kind = "caption"
        caption_text = _caption_text(blocks, index, match)
        panel = (match.group("panel") or "").strip("()")
        if label in target:
            existing = target[label]
            if panel:
                panels = set(filter(None, str(existing.metadata.get("subfigures") or "").split(",")))
                panels.add(panel)
                existing.metadata["subfigures"] = ",".join(sorted(panels))
            continue
        target[label] = LocatedElement(
            id=f"{kind}:{label}", kind=f"{kind}_caption", label=label,
            block_id=block.id, source_path=block.source_path,
            page_index=block.page_index, box=block.box,
            metadata={
                "caption_text": caption_text,
                "source": "caption_rule",
                "region_status": "caption_only" if not is_table else None,
                "structure_status": "unavailable" if is_table else None,
                "subfigures": panel or None,
            },
        )
    return list(figures.values()), list(tables.values())


def reconcile_docx_tables(objects: list[LocatedElement], captions: list[LocatedElement]) -> list[LocatedElement]:
    result = list(objects)
    for caption in captions:
        match = BODY_INDEX.match(caption.source_path or "")
        caption_index = int(match.group(1)) if match else None
        candidates = []
        if caption_index is not None:
            for table in result:
                table_match = BODY_INDEX.match(table.source_path or "")
                if table.kind == "ooxml_table" and table_match:
                    distance = int(table_match.group(1)) - caption_index
                    if 0 < distance <= 2 and table.label is None:
                        candidates.append((distance, table))
        if candidates:
            table = min(candidates, key=lambda item: item[0])[1]
            table.label = caption.label
            table.block_id = caption.block_id
            table.metadata["caption_text"] = caption.metadata.get("caption_text")
            table.metadata["source"] = "ooxml_table+caption_rule"
            table.metadata["structure_status"] = "rows_columns_available"
        else:
            result.append(caption)
    return result


def detect_unlabeled_pdf_tables(words: list[dict], page_index: int, page_width: float, page_height: float) -> list[LocatedElement]:
    """Find strongly aligned numeric grids; do not infer cell spans or captions."""
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda item: (item["top"], item["x0"])):
        if not page_height * 0.15 < word["top"] < page_height * 0.9:
            continue
        row = next((existing for existing in rows if abs(existing[0]["top"] - word["top"]) <= 3), None)
        if row is None:
            row = []
            rows.append(row)
        row.append(word)
    candidates: list[LocatedElement] = []
    used: set[int] = set()
    for index in range(len(rows) - 2):
        if index in used:
            continue
        triple = [sorted(row, key=lambda item: item["x0"]) for row in rows[index:index + 3]]
        if any(len(row) != 3 for row in triple):
            continue
        tops = [row[0]["top"] for row in triple]
        if not (8 <= tops[1] - tops[0] <= 32 and 8 <= tops[2] - tops[1] <= 32):
            continue
        if any(max(row[col]["x0"] for row in triple) - min(row[col]["x0"] for row in triple) > 9 for col in range(3)):
            continue
        numeric = lambda row: sum(bool(re.fullmatch(r"[+-]?\d+(?:\.\d+)?", word["text"])) for word in row)
        if numeric(triple[1]) < 2 or numeric(triple[2]) < 2:
            continue
        if any(re.match(r"(?i)fig(?:ure)?\.?|table|references", word["text"]) for row in triple for word in row):
            continue
        all_words = [word for row in triple for word in row]
        box = Box(
            x0=min(word["x0"] for word in all_words), top=min(word["top"] for word in all_words),
            x1=max(word["x1"] for word in all_words), bottom=max(word["bottom"] for word in all_words),
        )
        candidates.append(LocatedElement(
            id=f"table_unlabeled_p{page_index + 1}_{len(candidates) + 1}", kind="table_region_unlabeled",
            page_index=page_index, box=box,
            metadata={"source": "aligned_numeric_grid", "rows": 3, "columns": 3, "structure_status": "geometry_only"},
        ))
        used.update({index, index + 1, index + 2})
    return candidates
