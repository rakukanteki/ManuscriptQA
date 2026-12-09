"""Extraction invariants checked before a result is made visible."""

from manuproof.parsing.models import StructuredDocument


def validate_document(document: StructuredDocument) -> None:
    ids = [block.id for block in document.blocks]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate source block IDs")
    by_id = {block.id: block for block in document.blocks}
    for block in document.blocks:
        if len(block.normalization_map) != len(block.normalized_text):
            raise ValueError("Invalid normalization map")
        if any(index < 0 or index >= len(block.original_text) for index in block.normalization_map):
            raise ValueError("Normalization offset outside original text")
    anchors = [citation.anchor for citation in document.citations] + [entry.anchor for entry in document.bibliography]
    for anchor in anchors:
        block = by_id.get(anchor.block_id)
        if block is None or block.original_text[anchor.start_offset:anchor.end_offset] != anchor.quote:
            raise ValueError("Source anchor does not match original text")
        if anchor.page_index is not None:
            page = document.pages[anchor.page_index]
            for box in anchor.boxes:
                if not (0 <= box.x0 <= box.x1 <= page.width + 1 and 0 <= box.top <= box.bottom <= page.height + 1):
                    raise ValueError("Source box outside page")
