"""Conservative section classification from explicit headings and style evidence."""

import re

from manuproof.parsing.models import Section, TextBlock

SECTION_PATTERNS = [
    ("abstract", r"abstract|summary"),
    ("keywords", r"keywords?|index terms"),
    ("introduction", r"introduction|background"),
    ("related_work", r"related work|literature review|prior work"),
    ("methodology", r"methods?|methodology|materials and methods|experimental setup|proposed approach"),
    ("results", r"results?(?: and discussion)?|experiments?|evaluation"),
    ("discussion", r"discussion|analysis"),
    ("conclusion", r"conclusions?(?: and limitations)?|closing remarks"),
    ("acknowledgments", r"acknowledg(e)?ments?"),
    ("references", r"references|bibliography|works cited"),
    ("appendix", r"appendix|appendices"),
    ("supplementary", r"supplementary (materials?|information|data)"),
]


def section_kind(title: str) -> str:
    repaired = re.sub(r"\b([A-Z])\s+(?=[A-Z]{3,}\b)", r"\1", title.strip())
    normalized = re.sub(r"^\s*(?:[IVXLC]+|\d+(?:\.\d+)*)[.\s:-]+", "", repaired, flags=re.IGNORECASE).strip().lower()
    for kind, pattern in SECTION_PATTERNS:
        if re.fullmatch(pattern, normalized, flags=re.IGNORECASE):
            return kind
    return "other"


def build_sections(blocks: list[TextBlock]) -> list[Section]:
    sections: list[Section] = []
    stack: list[Section] = []
    for block in blocks:
        recognized = section_kind(block.original_text) != "other" and len(block.original_text) < 100
        if (block.heading_level is not None or recognized) and block.kind not in {"title", "caption"}:
            level = block.heading_level or 1
            while stack and stack[-1].level >= level:
                stack.pop()
            section = Section(
                id=f"section_{len(sections) + 1}", title=block.original_text.strip(),
                kind=section_kind(block.original_text), level=level,
                heading_block_id=block.id, parent_id=stack[-1].id if stack else None,
            )
            sections.append(section)
            stack.append(section)
        elif stack:
            stack[-1].block_ids.append(block.id)
    return sections
