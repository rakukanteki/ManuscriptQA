"""Reference-list segmentation with source-preserving PDF line offsets."""

import re
from dataclasses import dataclass

from manuproof.parsing.anchors import anchor_for
from manuproof.parsing.models import BibliographyEntry, Section, TextBlock

NUMBER = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+")
DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.IGNORECASE)
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
QUOTED_TITLE = re.compile(r"[“\"]([^”\"]{5,200})[”\"]")
UNNUMBERED_START = re.compile(r"^\s*[A-Z][A-Za-zÀ-ÿ'-]+,\s*[A-Z]", re.UNICODE)


@dataclass
class Fragment:
    block: TextBlock
    start: int
    end: int
    text: str


def _fragments(block: TextBlock) -> list[Fragment]:
    result: list[Fragment] = []
    offset = 0
    for line in block.original_text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if content.strip():
            result.append(Fragment(block, offset, offset + len(content), content))
        offset += len(line)
    return result


def extract_bibliography(blocks: list[TextBlock], sections: list[Section]) -> list[BibliographyEntry]:
    by_id = {block.id: block for block in blocks}
    entries: list[BibliographyEntry] = []
    for section in sections:
        if section.kind != "references":
            continue
        fragments = [fragment for block_id in section.block_ids for fragment in _fragments(by_id[block_id])]
        numbered_style = any(NUMBER.match(fragment.text) for fragment in fragments)
        groups: list[list[Fragment]] = []
        for block_id in section.block_ids:
            block = by_id[block_id]
            for index, fragment in enumerate(_fragments(block)):
                is_numbered = NUMBER.match(fragment.text) is not None
                is_author_start = not numbered_style and index == 0 and UNNUMBERED_START.match(fragment.text) is not None
                if is_numbered or is_author_start or not groups:
                    groups.append([fragment])
                else:
                    groups[-1].append(fragment)
        for group in groups:
            first = group[0]
            raw = "\n".join(fragment.text for fragment in group)
            number = NUMBER.match(first.text)
            doi = DOI.search(raw)
            year = YEAR.search(raw)
            title = QUOTED_TITLE.search(raw)
            entries.append(BibliographyEntry(
                id=f"reference_{len(entries) + 1}", raw=raw,
                number=int(number.group(1) or number.group(2)) if number else None,
                title=title.group(1) if title else None,
                year=int(year.group()) if year else None,
                doi=doi.group().rstrip(".,;") if doi else None,
                anchor=anchor_for(first.block, first.start, first.end),
                block_ids=list(dict.fromkeys(fragment.block.id for fragment in group)),
            ))
    return entries
