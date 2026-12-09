"""Whitespace normalization with reversible Unicode code-point offsets."""

import unicodedata


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    output: list[str] = []
    offsets: list[int] = []
    pending_space: int | None = None
    for index, character in enumerate(text):
        if character.isspace():
            if output and pending_space is None:
                pending_space = index
            continue
        if pending_space is not None:
            output.append(" ")
            offsets.append(pending_space)
            pending_space = None
        for normalized in unicodedata.normalize("NFC", character):
            output.append(normalized)
            offsets.append(index)
    return "".join(output), offsets
