"""Deterministic source spans and PDF word boxes."""

from manuproof.parsing.models import Box, SourceAnchor, TextBlock


def union_box(boxes: list[Box]) -> Box | None:
    if not boxes:
        return None
    return Box(x0=min(box.x0 for box in boxes), top=min(box.top for box in boxes), x1=max(box.x1 for box in boxes), bottom=max(box.bottom for box in boxes))


def anchor_for(block: TextBlock, start: int, end: int) -> SourceAnchor:
    if not 0 <= start < end <= len(block.original_text):
        raise ValueError("Anchor offsets exceed source block")
    boxes: list[Box] = []
    line_ids: list[str] = []
    run_indexes: list[int] = []
    for line in block.lines:
        if line.start_offset < end and line.end_offset > start:
            line_ids.append(line.id)
            overlap = [span.box for span in line.spans if span.box and span.start_offset < end and span.end_offset > start]
            line_box = union_box(overlap)
            if line_box:
                boxes.append(line_box)
    for index, span in enumerate(block.spans):
        if span.start_offset < end and span.end_offset > start:
            run_indexes.append(index)
    quote = block.original_text[start:end]
    return SourceAnchor(
        id=f"{block.id}:{start}:{end}", block_id=block.id,
        start_offset=start, end_offset=end, quote=quote,
        page_index=block.page_index, boxes=boxes, line_ids=line_ids,
        source_path=block.source_path, run_indexes=run_indexes,
        coordinate_system="top_left_points_rotation_applied" if block.page_index is not None else None,
        page_rotation=block.page_rotation,
        page_width=block.page_width, page_height=block.page_height,
    )
