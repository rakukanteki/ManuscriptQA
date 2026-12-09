"""Citation-group detection and conservative bibliography linking."""

import re

from manuproof.parsing.anchors import anchor_for
from manuproof.parsing.models import BibliographyEntry, Citation, Section, TextBlock

NUMERIC = re.compile(r"\[(\d+(?:\s*[-–]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–]\s*\d+)?)*)\]")
AUTHOR_YEAR_GROUP = re.compile(r"\([^()]*\b(?:19|20)\d{2}[a-z]?[^()]*\)")
AUTHOR_YEAR_ITEM = re.compile(
    r"(?P<author>[A-Z][A-Za-zÀ-ÿ'-]+(?:\s+et\s+al\.)?(?:\s*(?:&|and)\s*[A-Z][A-Za-zÀ-ÿ'-]+)?),?\s+(?P<year>(?:19|20)\d{2}[a-z]?)"
)
NARRATIVE = re.compile(r"\b(?P<author>[A-Z][A-Za-zÀ-ÿ'-]+(?:\s+et\s+al\.)?)\s+\((?P<year>(?:19|20)\d{2}[a-z]?)\)")
REFERENCE_PREFIX = re.compile(r"^\s*(?:\[\d+\]|\d+\.)\s*")
REFERENCE_AUTHOR = re.compile(r"^\s*([A-Z][A-Za-zÀ-ÿ'-]+)(?:,|\s)")
YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")


def _numbers(raw: str) -> list[int]:
    values: list[int] = []
    for item in raw.strip("[]").split(","):
        parts = re.split(r"\s*[-–]\s*", item.strip())
        if len(parts) == 2:
            start, end = map(int, parts)
            if 0 <= end - start <= 100:
                values.extend(range(start, end + 1))
        elif parts[0].isdigit():
            values.append(int(parts[0]))
    return values


def _author_key(author: str, year: str) -> tuple[str, str]:
    return author.split()[0].strip(".,").casefold(), year[:4]


def _reference_maps(entries: list[BibliographyEntry]) -> tuple[dict[int, str], dict[tuple[str, str], list[str]]]:
    by_number = {entry.number: entry.id for entry in entries if entry.number is not None}
    by_author_year: dict[tuple[str, str], list[str]] = {}
    for entry in entries:
        prefix = REFERENCE_PREFIX.sub("", entry.raw)
        author = REFERENCE_AUTHOR.match(prefix)
        year = YEAR.search(entry.raw)
        if author and year:
            by_author_year.setdefault(_author_key(author.group(1), year.group()), []).append(entry.id)
    return by_number, by_author_year


def extract_citations(blocks: list[TextBlock], sections: list[Section], bibliography: list[BibliographyEntry] | None = None) -> list[Citation]:
    reference_blocks = {block_id for section in sections if section.kind == "references" for block_id in section.block_ids}
    by_number, by_author_year = _reference_maps(bibliography or [])
    citations: list[Citation] = []
    for block in blocks:
        if block.id in reference_blocks or block.kind in {"title", "heading", "caption", "table_cell", "equation"}:
            continue
        text = block.original_text
        candidates: list[tuple[int, int, str, list[int], list[tuple[str, str]]]] = []
        for match in NUMERIC.finditer(text):
            numbers = _numbers(match.group())
            if numbers and all(number > 0 for number in numbers):
                candidates.append((match.start(), match.end(), "numeric", numbers, []))
        for match in AUTHOR_YEAR_GROUP.finditer(text):
            keys = [_author_key(item.group("author"), item.group("year")) for item in AUTHOR_YEAR_ITEM.finditer(match.group())]
            if keys:
                candidates.append((match.start(), match.end(), "author_year", [], keys))
        for match in NARRATIVE.finditer(text):
            candidates.append((match.start(), match.end(), "author_year", [], [_author_key(match.group("author"), match.group("year"))]))
        for start, end, style, numbers, author_keys in sorted(candidates):
            reference_ids: list[str] = []
            unresolved: list[str] = []
            if style == "numeric":
                for number in numbers:
                    if number in by_number:
                        reference_ids.append(by_number[number])
                    else:
                        unresolved.append(str(number))
            else:
                for key in author_keys:
                    matches = by_author_year.get(key, [])
                    if len(matches) == 1:
                        reference_ids.append(matches[0])
                    else:
                        unresolved.append(f"{key[0]}:{key[1]}")
            anchor = anchor_for(block, start, end)
            citations.append(Citation(
                id=f"citation:{anchor.id}", style=style, raw=text[start:end], anchor=anchor,
                reference_numbers=numbers, reference_ids=reference_ids,
                unresolved_markers=unresolved,
            ))
    return citations
